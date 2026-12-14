import argparse
import asyncio
import json
import statistics
import time
import uuid

import httpx
import websockets

BODY = "x" * 100            # every test message has a 100-character body
TAG = str(int(time.time()))  # makes usernames unique on each run


# ---------- one fake phone ----------

class Phone:
    def __init__(self, server, token, user_id, protocol):
        self.server, self.token, self.user_id, self.protocol = server, token, user_id, protocol
        self.arrived = {}            # message id -> time it arrived here
        self.tasks = []

    async def connect(self):
        if self.protocol == "ws":
            ws_url = self.server.replace("http", "ws", 1)
            self.ws = await websockets.connect(f"{ws_url}/ws?token={self.token}&lastSeq=999999999")
            self.tasks.append(asyncio.create_task(self._read_ws()))
        else:
            self.http = httpx.AsyncClient(base_url=self.server, timeout=None)
            opened = asyncio.Event()
            self.tasks.append(asyncio.create_task(self._read_sse(opened)))
            self.tasks.append(asyncio.create_task(self._ping()))
            await opened.wait()

    def _note(self, msg):
        if msg.get("type") == "msg":
            self.arrived[msg["id"]] = time.perf_counter()

    async def _read_ws(self):
        async for text in self.ws:
            self._note(json.loads(text))

    async def _read_sse(self, opened):
        url = f"/api/stream?token={self.token}&lastSeq=999999999"
        async with self.http.stream("GET", url) as response:
            opened.set()
            async for line in response.aiter_lines():
                if line.startswith("data: "):
                    self._note(json.loads(line[6:]))

    async def _ping(self):                      # SSE heartbeat, like M3's page
        while True:
            await asyncio.sleep(3)
            await self.http.post("/api/ping", headers={"Authorization": f"Bearer {self.token}"})

    async def send(self, chat):
        """Send one message; return (its id, the time it was sent)."""
        msg = {"id": str(uuid.uuid4()), "type": "msg", "chat": chat,
               "ts": int(time.time() * 1000), "body": BODY, "seq": None}
        sent_at = time.perf_counter()
        if self.protocol == "ws":
            await self.ws.send(json.dumps(msg))
        else:
            await self.http.post("/api/send", json=msg, headers={"Authorization": f"Bearer {self.token}"})
        return msg["id"], sent_at

    async def close(self):
        for task in self.tasks:
            task.cancel()
        if self.protocol == "ws":
            await self.ws.close()
        else:
            await self.http.aclose()


# ---------- helpers ----------

async def make_phones(server, count, protocol, prefix):
    """Register + log in `count` users and connect a phone for each."""
    phones = []
    async with httpx.AsyncClient(base_url=server) as http:
        for i in range(count):
            name = f"{prefix}{TAG}_{i}"
            await http.post("/api/register", json={"username": name, "password": "pw"})
            data = (await http.post("/api/login", json={"username": name, "password": "pw"})).json()
            phones.append(Phone(server, data["token"], data["user_id"], protocol))
    await asyncio.gather(*(p.connect() for p in phones))
    await asyncio.sleep(0.5)
    return phones


async def wait_for(phone, msg_id, timeout=5):
    """Wait until `phone` has received message `msg_id`; return arrival time or None (lost)."""
    end = time.perf_counter() + timeout
    while msg_id not in phone.arrived and time.perf_counter() < end:
        await asyncio.sleep(0.0005)
    return phone.arrived.get(msg_id)


def summary(latencies_ms, lost):
    s = sorted(latencies_ms)
    return {
        "samples": len(s), "lost": lost,
        "mean": round(statistics.mean(s), 2),
        "median": round(statistics.median(s), 2),
        "p95": round(s[int(len(s) * 0.95) - 1], 2),
        "min": round(s[0], 2), "max": round(s[-1], 2),
    }


# ---------- the measurements ----------

async def pairs_test(server, protocol, clients, per_pair):
    """`clients` phones in pairs, every pair chatting AT THE SAME TIME.
    Each sender sends `per_pair` messages one after another to its partner."""
    phones = await make_phones(server, clients, protocol, f"{protocol}p")
    latencies, lost = [], 0

    async def one_pair(sender, receiver):
        nonlocal lost
        for _ in range(per_pair):
            msg_id, sent_at = await sender.send(f"user:{receiver.user_id}")
            got_at = await wait_for(receiver, msg_id)
            if got_at is None:
                lost += 1
            else:
                latencies.append((got_at - sent_at) * 1000)
            await asyncio.sleep(0.05)

    pairs = [(phones[i], phones[i + 1]) for i in range(0, clients - 1, 2)]
    await asyncio.gather(*(one_pair(a, b) for a, b in pairs))
    for p in phones:
        await p.close()
    return summary(latencies, lost)


async def group_test(server, protocol, size, messages):
    """Extra feature: one sender, a group of `size` members.
    Latency = time until the LAST member has the message (the whole fan-out)."""
    phones = await make_phones(server, size, protocol, f"{protocol}g")
    sender, members = phones[0], phones[1:]
    async with httpx.AsyncClient(base_url=server) as http:
        group_id = (await http.post("/api/groups",
                                    json={"name": f"bench{TAG}", "member_ids": [m.user_id for m in members]},
                                    headers={"Authorization": f"Bearer {sender.token}"})).json()["group_id"]
    latencies, lost = [], 0
    for _ in range(messages):
        msg_id, sent_at = await sender.send(f"group:{group_id}")
        arrivals = await asyncio.gather(*(wait_for(m, msg_id) for m in members))
        if None in arrivals:
            lost += 1
        else:
            latencies.append((max(arrivals) - sent_at) * 1000)
        await asyncio.sleep(0.05)
    for p in phones:
        await p.close()
    return summary(latencies, lost)


# ---------- run everything, write the tables ----------

async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", default="http://localhost:8000")
    parser.add_argument("--messages", type=int, default=30, help="messages per sender")
    args = parser.parse_args()

    rows = []
    print(f"server={args.server}  body={len(BODY)} chars  messages per sender={args.messages}\n")
    for protocol in ("ws", "sse"):
        for clients in (2, 10, 50, 100):
            r = await pairs_test(args.server, protocol, clients, args.messages)
            rows.append({"test": "1:1 pairs", "protocol": protocol, "clients": clients, **r})
            print(rows[-1])
        for size in (3, 10, 25):
            r = await group_test(args.server, protocol, size, args.messages)
            rows.append({"test": "group fan-out", "protocol": protocol, "clients": size, **r})
            print(rows[-1])

    cols = ["test", "protocol", "clients", "samples", "lost", "mean", "median", "p95", "min", "max"]
    with open("bench/results.csv", "w") as f:
        f.write(",".join(cols) + "\n")
        for r in rows:
            f.write(",".join(str(r[c]) for c in cols) + "\n")
    with open("bench/results.md", "w") as f:
        f.write(f"Server: {args.server} · body {len(BODY)} chars · {args.messages} messages per sender · times in ms\n\n")
        f.write("| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n")
        for r in rows:
            f.write("| " + " | ".join(str(r[c]) for c in cols) + " |\n")
    print("\nSaved bench/results.md and bench/results.csv")


if __name__ == "__main__":
    asyncio.run(main())