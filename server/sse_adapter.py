import asyncio
import json
import time

import anyio
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

try:
    from . import core, db, stats  
except ImportError:
    import core, db, stats         


def user_from_request(request):
    token = request.query_params.get("token") or request.headers.get("authorization", "").replace("Bearer ", "")
    return db.get_user_from_token(token)

def last_seq_from(request):
    value = request.headers.get("last-event-id") or request.query_params.get("lastSeq") or "0"
    return int(value) if value.isdigit() else 0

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
    await core.connect(user_id, conn, last_seq_from(request))    
    stats.connected("sse")              

    async def events():
        try:
            while True:
                try:
                    msg = await asyncio.wait_for(conn.queue.get(), timeout=3) 
                    event = format_event(msg)
                    stats.message_out(len(event.encode()))
                    yield event                                     
                except asyncio.TimeoutError:                                    
                    pass
                if time.time() - conn.last_seen > 10:                      
                    break                                                   
        finally:                                   
            streams[user_id].discard(conn)          
            stats.disconnected("sse")
            with anyio.CancelScope(shield=True): 
                await core.disconnect(user_id, conn) 
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

async def send(request):
    user_id = user_from_request(request)                  
    if user_id is None:
        return JSONResponse({"error": "please log in"}, status_code=401)
    mark_alive(user_id)
    try:
        raw = await request.body()
        msg = await request.json()                       
    except ValueError:
        return JSONResponse({"error": "body must be JSON"}, status_code=400)
    stats.message_in(len(raw))
    msg["from"] = user_id                                 
    await core.handle(user_id, msg)                      
    return JSONResponse({"ok": True})

routes = [
    Route("/api/stream", stream, methods=["GET"]),
    Route("/api/send", send, methods=["POST"]),
    Route("/api/ping", ping, methods=["POST"]),
]