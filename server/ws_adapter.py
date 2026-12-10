import json
from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocketDisconnect
from . import core, db, stats


# Tiny wrapper around a Starlette WebSocket so core.py stays transport-agnostic.
class WSConn:
    # Store the underlying WebSocket object.
    def __init__(self, websocket):
        self.websocket = websocket

    # Serialize a message dict to JSON, send it, and record outgoing bytes.
    async def send(self, msg):
        text = json.dumps(msg, ensure_ascii=False)
        await self.websocket.send_text(text)
        stats.message_out(len(text.encode()))


# Handle a WebSocket client connection from handshake to disconnect.
async def ws_endpoint(websocket):
    token = websocket.query_params.get("token", "")
    try:
        last_seq = int(websocket.query_params.get("lastSeq", 0))
    except ValueError:
        last_seq = 0

    user_id = db.get_user_from_token(token)
    if user_id is None:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    conn = WSConn(websocket)
    stats.connected("ws")
    await core.connect(user_id, conn, last_seq)

    try:
        while True:
            text = await websocket.receive_text()
            stats.message_in(len(text.encode()))
            try:
                msg = json.loads(text)
            except ValueError:
                await conn.send({"type": "error", "body": "invalid JSON"})
                continue
            await core.handle(user_id, msg)
    except (WebSocketDisconnect, Exception):
        pass
    finally:
        stats.disconnected("ws")
        await core.disconnect(user_id, conn)


routes = [WebSocketRoute("/ws", ws_endpoint)]
