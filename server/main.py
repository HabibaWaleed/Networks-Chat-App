from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles
import uvicorn

import qr
from . import auth, sse_adapter, stats, ws_adapter

app = Starlette(
    routes=[
        # Member 3: stats dashboard and API
        *stats.routes,
        # Member 2: registration, login, users, and groups
        *auth.routes,
        # Member 3: SSE fallback transport
        *sse_adapter.routes,
        # Member 1: WebSocket transport
        *ws_adapter.routes,
        # Static client files (must be last so API/WS routes match first)
        Mount("/", StaticFiles(directory="client", html=True)),
    ]
)

if __name__ == "__main__":
    qr.show_qr()
    stats.open_in_browser()
    # ws_ping_interval=5 and ws_ping_timeout=5 detect dead phones (e.g. airplane mode) within ~10s.
    uvicorn.run(app, host="0.0.0.0", port=8000, ws_ping_interval=5, ws_ping_timeout=5)
