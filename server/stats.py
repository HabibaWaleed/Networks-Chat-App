import time
import qr
from collections import deque
from pathlib import Path
from starlette.responses import JSONResponse, HTMLResponse
from starlette.routing import Route
import threading
import webbrowser

WINDOW = 3          

connections = {"ws": 0, "sse": 0}   
total_messages = 0
total_bytes = 0
recent = deque()   


def connected(protocol):
    connections[protocol] += 1


def disconnected(protocol):
    connections[protocol] -= 1


def message_in(nbytes):
    global total_messages, total_bytes
    total_messages += 1
    total_bytes += nbytes
    recent.append((time.time(), True, nbytes))


def message_out(nbytes):
    global total_bytes
    total_bytes += nbytes
    recent.append((time.time(), False, nbytes))


def snapshot():
    now = time.time()
    while recent and recent[0][0] < now - WINDOW:   # forget events older than WINDOW
        recent.popleft()
    msgs = sum(1 for t, is_msg, n in recent if is_msg)
    nbytes = sum(n for t, is_msg, n in recent)
    return {
        "connections": connections,
        "active": sum(connections.values()),
        "msgs_per_sec": round(msgs / WINDOW, 1),
        "bytes_per_sec": round(nbytes / WINDOW),
        "total_messages": total_messages,
        "total_bytes": total_bytes,
    }

async def stats_api(request):
    return JSONResponse(snapshot())

PAGE_FILE = Path(__file__).parent / "stats.html"

async def stats_page(request):
    html = PAGE_FILE.read_text(encoding="utf-8")
    html = html.replace("{{QR}}", qr.qr_svg()).replace("{{URL}}", qr.chat_url())
    return HTMLResponse(html)

def open_in_browser(port=8000, delay=1):
    url = f"http://localhost:{port}/stats"
    threading.Timer(delay, webbrowser.open, args=[url]).start()

routes = [
    Route("/stats", stats_page, methods=["GET"]),
    Route("/api/stats", stats_api, methods=["GET"]),
]