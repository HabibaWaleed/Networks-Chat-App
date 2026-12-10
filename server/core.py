import time
from . import db

# Maps user_id -> set of live connection objects.
online = {}


# Send a message dict to all live connections of one user, removing dead ones.
async def send_to(user_id, msg):
    sent = 0
    for conn in list(online.get(user_id, ())):  # iterate over a copy
        try:
            await conn.send(msg)
            sent += 1
        except Exception:
            # Remove broken connection so it does not block other devices.
            conns = online.get(user_id)
            if conns:
                conns.discard(conn)
                if not conns:
                    online.pop(user_id, None)
    return sent


# Register a new connection, replay missed messages, and sync online presence.
async def connect(user_id, conn, last_seq=0):
    is_first = user_id not in online or len(online[user_id]) == 0
    online.setdefault(user_id, set()).add(conn)

    # Replay missed messages in order to this new connection only.
    for msg in db.get_missed(user_id, last_seq):
        try:
            await conn.send(msg)
        except Exception:
            break

    # Tell everyone online if this user just came online.
    if is_first:
        presence = {"type": "presence", "from": user_id, "body": "online"}
        for uid in list(online):
            await send_to(uid, presence)

    # Tell the new connection who is already online.
    for uid in list(online):
        if uid != user_id:
            try:
                await conn.send({"type": "presence", "from": uid, "body": "online"})
            except Exception:
                break


# Remove a connection and broadcast offline presence if no connections remain.
async def disconnect(user_id, conn):
    conns = online.get(user_id)
    if not conns:
        return
    conns.discard(conn)
    if not conns:
        online.pop(user_id, None)
        presence = {"type": "presence", "from": user_id, "body": "offline"}
        for uid in list(online):
            await send_to(uid, presence)


# Return the list of recipient user_ids for a chat target (excluding sender).
def _get_targets(chat, sender_id):
    kind, target = chat.split(":", 1)
    if kind == "user":
        uid = int(target)
        return [] if uid == sender_id else [uid]
    if kind == "group":
        members = db.get_group_members(int(target))
        if sender_id not in members:
            raise ValueError("you are not a member of this group")
        return [uid for uid in members if uid != sender_id]
    raise ValueError("invalid chat target")


# Handle an incoming message dict from user_id without ever crashing.
async def handle(user_id, msg):
    try:
        if not isinstance(msg, dict):
            raise ValueError("message must be a JSON object")

        msg_type = msg.get("type")

        if msg_type == "msg":
            msg_id = msg.get("id")
            chat = msg.get("chat")
            body = msg.get("body")

            if not isinstance(msg_id, str) or not msg_id:
                raise ValueError("id must be a non-empty string")
            if not isinstance(chat, str) or not (chat.startswith("user:") or chat.startswith("group:")):
                raise ValueError("chat must start with 'user:' or 'group:'")
            if not isinstance(body, str) or not body or len(body) >= 5000:
                raise ValueError("body must be a non-empty string under 5000 chars")

            msg["from"] = user_id  # never trust client-supplied sender
            if msg.get("ts") is None:
                msg["ts"] = int(time.time() * 1000)

            targets = _get_targets(chat, user_id)

            # Save to DB first; None means duplicate id.
            seq = db.save_message(msg)
            if seq is None:
                old_seq = db.get_seq_by_id(msg_id)
                await send_to(user_id, {"type": "ack", "id": msg_id, "seq": old_seq})
                return

            await send_to(user_id, {"type": "ack", "id": msg_id, "seq": seq})

            # Deliver only to intended recipients.
            delivered_count = 0
            for uid in targets:
                delivered_count += await send_to(uid, msg)

            # Mark 1:1 message as delivered if at least one live connection received it.
            if chat.startswith("user:") and delivered_count > 0:
                db.set_status(msg_id, "delivered")
                await send_to(user_id, {"type": "delivered", "id": msg_id})

        elif msg_type == "typing":
            chat = msg.get("chat")
            if not isinstance(chat, str) or not (chat.startswith("user:") or chat.startswith("group:")):
                raise ValueError("chat must start with 'user:' or 'group:'")
            relay = {"type": "typing", "from": user_id, "chat": chat}
            for uid in _get_targets(chat, user_id):
                await send_to(uid, relay)

        elif msg_type == "read":
            msg_id = msg.get("id")
            chat = msg.get("chat")
            if not isinstance(msg_id, str) or not msg_id:
                raise ValueError("id must be a non-empty string")
            if not isinstance(chat, str) or not chat.startswith("user:"):
                raise ValueError("chat must be 'user:<id>'")
            db.set_status(msg_id, "read")
            target_id = int(chat.split(":", 1)[1])
            await send_to(target_id, {"type": "read", "id": msg_id, "from": user_id})

        else:
            raise ValueError(f"unknown message type: {msg_type}")

    except Exception as e:
        await send_to(user_id, {"type": "error", "body": str(e)})
