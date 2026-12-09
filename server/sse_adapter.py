import asyncio
import json
import time

from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

try:
    from . import core, db   
except ImportError:
    import core, db           


def user_from_request(request):
    token = request.query_params.get("token") or request.headers.get("authorization", "").replace("Bearer ", "")
    return db.get_user_from_token(token)


class SSEConn:
    def __init__(self, user_id):
        self.user_id = user_id
        self.queue = asyncio.Queue()     
        self.last_seen = time.time()      

    async def send(self, msg):           
        await self.queue.put(msg)


streams = {}    

def mark_alive(user_id):
    for conn in streams.get(user_id, []):
        conn.last_seen = time.time()


async def ping(request):
    user_id = user_from_request(request)
    if user_id is None:
        return JSONResponse({"error": "please log in"}, status_code=401)
    mark_alive(user_id)
    return JSONResponse({"ok": True})

def format_event(msg):
    data = json.dumps(msg, ensure_ascii=False)    
    return f"data: {data}\n\n"

async def stream(request):
    user_id = user_from_request(request)
    if user_id is None:
        return JSONResponse({"error": "please log in"}, status_code=401)

    conn = SSEConn(user_id)                         
    if user_id not in streams:
        streams[user_id] = set()
    streams[user_id].add(conn)                     
    await core.connect(user_id, conn)               

    async def events():
        try:
            while True:
                try:
                    msg = await asyncio.wait_for(conn.queue.get(), timeout=3)   # step 1
                    yield format_event(msg)                                     # step 2
                except asyncio.TimeoutError:                                    # step 3: 3 s, nothing came
                    pass
                if time.time() - conn.last_seen > 10:                       # silent for 10+ s?
                    break                                                   # Bob is gone: leave the loop
        finally:                                    # runs however the loop ends: break, closed tab, error
            streams[user_id].discard(conn)          # take the form off the list
            await core.disconnect(user_id, conn)    # tell the sorting room he left

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

async def send(request):
    user_id = user_from_request(request)                  # wristband check
    if user_id is None:
        return JSONResponse({"error": "please log in"}, status_code=401)
    mark_alive(user_id)
    try:
        msg = await request.json()                        # body text -> dict (one POST = one message)
    except ValueError:
        return JSONResponse({"error": "body must be JSON"}, status_code=400)
    msg["from"] = user_id                                 # trust the token, not what the phone claims
    await core.handle(user_id, msg)                       # hand it to the sorting room
    return JSONResponse({"ok": True})

routes = [
    Route("/api/stream", stream, methods=["GET"]),
    Route("/api/send", send, methods=["POST"]),
    Route("/api/ping", ping, methods=["POST"]),
]