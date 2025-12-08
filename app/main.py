import logging
import os
import traceback
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Dict, Optional, cast

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.websockets import WebSocketState

from .agent import AgentManager

ROOT_DIR = Path(__file__).resolve().parent.parent
UI_BUILD_DIR = ROOT_DIR / "ui" / "build"
INDEX_PATH = UI_BUILD_DIR / "index.html"

# Configure app-level logging to show context window debugging
logging.basicConfig(
    level=logging.DEBUG if os.environ.get("DEBUG") else logging.INFO,
    format="%(levelname)s:%(name)s:%(message)s",
)
# Always enable debug for our app modules
logging.getLogger("app").setLevel(logging.DEBUG)

logger = logging.getLogger(__name__)


class WebSocketPingPongFilter(logging.Filter):
    """Filter out noisy websocket ping/pong debug messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage().lower()
        if "ping" in msg or "pong" in msg or "keepalive" in msg:
            return False
        return True


def _setup_logging_filters() -> None:
    """Apply filters to reduce log noise."""
    ping_filter = WebSocketPingPongFilter()
    for logger_name in ["uvicorn", "uvicorn.error", "websockets", "websockets.protocol"]:
        logging.getLogger(logger_name).addFilter(ping_filter)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _setup_logging_filters()
    manager = AgentManager()
    app.state.manager = manager
    try:
        yield
    finally:
        try:
            await manager.shutdown()
        finally:
            app.state.manager = None


app = FastAPI(lifespan=lifespan)
app.mount(
    "/_app",
    StaticFiles(directory=str(UI_BUILD_DIR / "_app"), check_dir=False),
    name="ui-assets",
)
app.mount(
    "/config",
    StaticFiles(directory=str(UI_BUILD_DIR / "config"), check_dir=False),
    name="ui-config",
)


def get_manager() -> AgentManager:
    manager: Optional[AgentManager] = getattr(app.state, "manager", None)
    if not manager:
        raise RuntimeError("Agent manager not initialized")
    return cast(AgentManager, manager)


@app.get("/")
async def index() -> HTMLResponse:
    if not INDEX_PATH.exists():
        return HTMLResponse(
            "<h1>UI missing</h1><p>The static UI has not been generated yet.</p>",
            status_code=500,
        )
    return HTMLResponse(INDEX_PATH.read_text(encoding="utf-8"))


@app.get("/robots.txt")
async def robots_txt():
    robots_path = UI_BUILD_DIR / "robots.txt"
    if robots_path.exists():
        return FileResponse(str(robots_path), media_type="text/plain")
    return PlainTextResponse("User-agent: *\nDisallow:", media_type="text/plain")


@app.get("/healthz")
async def healthz() -> Dict[str, str]:
    return {"status": "ok"}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    session_id = str(uuid.uuid4())
    manager = get_manager()
    session_registered = False
    try:
        await manager.register(session_id, websocket)
        session_registered = True
    except WebSocketDisconnect:
        logger.info("Websocket disconnected during session %s registration.", session_id)
        return
    except Exception as exc:  # pragma: no cover - defensive logging for UI surfacing
        summary = f"{exc.__class__.__name__}: {exc}"
        stack = traceback.format_exc().strip() or summary
        logger.exception("Failed to register websocket session %s", session_id)
        if websocket.application_state != WebSocketState.DISCONNECTED:
            try:
                await websocket.send_json(
                    {
                        "type": "system",
                        "level": "error",
                        "text": stack,
                    }
                )
            except Exception:
                pass
            try:
                await websocket.close(code=1011, reason=summary[:120])
            except RuntimeError:
                pass
        return
    try:
        while True:
            message = await websocket.receive_json()
            message_type = message.get("type")

            if message_type == "user_message":
                text = (message.get("text") or "").strip()
                if text:
                    await manager.handle_user_message(session_id, text)
            elif message_type == "confirmation_response":
                action_id = message.get("action_id")
                confirmed = bool(message.get("confirmed"))
                if action_id:
                    await manager.handle_confirmation(session_id, action_id, confirmed)
            else:
                await websocket.send_json(
                    {
                        "type": "system",
                        "level": "error",
                        "text": f"Unknown message type: {message_type}",
                    }
                )
    except WebSocketDisconnect:
        pass
    finally:
        try:
            if session_registered:
                await manager.unregister(session_id)
        except RuntimeError:
            # Manager may already be shutting down; ignore missing session.
            pass
