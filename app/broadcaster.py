from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional

from fastapi import WebSocket, WebSocketDisconnect
from uvicorn.protocols.utils import ClientDisconnected
from websockets.exceptions import ConnectionClosed, ConnectionClosedError, ConnectionClosedOK

LOGGER = logging.getLogger(__name__)


class WebSocketBroadcaster:
    """Serialize websocket writes so partial updates are never interleaved."""

    def __init__(self, websocket: WebSocket):
        self._websocket = websocket
        self._lock = asyncio.Lock()
        self._closed = False

    async def send(self, payload: Dict[str, Any]) -> None:
        async with self._lock:
            if self._closed:
                return
            try:
                await self._websocket.send_json(payload)
            except (WebSocketDisconnect, ClientDisconnected, ConnectionClosed, ConnectionClosedError, ConnectionClosedOK):
                if not self._closed:
                    LOGGER.info(
                        "Websocket closed while sending %s event; dropping further updates.",
                        payload.get("type", "unknown"),
                    )
                    self._closed = True
            except RuntimeError as exc:
                if "closed" in str(exc).lower():
                    if not self._closed:
                        LOGGER.info(
                            "RuntimeError while sending %s event; websocket likely closed: %s",
                            payload.get("type", "unknown"),
                            exc,
                        )
                        self._closed = True
                else:
                    raise
            except Exception:
                LOGGER.exception(
                    "Unexpected error while sending %s event over websocket.",
                    payload.get("type", "unknown"),
                )
                raise

    async def message(self, author: str, text: str) -> None:
        await self.send({"type": "message", "author": author, "text": text})

    async def system(self, level: str, text: str) -> None:
        await self.send({"type": "system", "level": level, "text": text})

    async def status(self, status: str) -> None:
        await self.send({"type": "status", "status": status})

    async def action(self, action_id: str, name: str, args: Dict[str, Any]) -> None:
        await self.send({"type": "action", "action_id": action_id, "name": name, "args": args})

    async def action_result(
        self,
        action_id: str,
        success: bool,
        *,
        error: Optional[str],
        url: Optional[str],
        screenshot: Optional[str],
    ) -> None:
        await self.send(
            {
                "type": "action_result",
                "action_id": action_id,
                "success": success,
                "error": error,
                "url": url,
                "screenshot": screenshot,
            }
        )

    async def confirmation_required(
        self, action_id: str, name: str, args: Dict[str, Any], explanation: str
    ) -> None:
        await self.send(
            {
                "type": "confirmation_required",
                "action_id": action_id,
                "name": name,
                "args": args,
                "explanation": explanation,
            }
        )

    async def confirmation_result(self, action_id: str, confirmed: bool) -> None:
        await self.send(
            {
                "type": "confirmation_result",
                "action_id": action_id,
                "confirmed": confirmed,
            }
        )

    async def thinking(self, text: str) -> None:
        """Send model's chain of thought to the UI."""
        await self.send({"type": "thinking", "text": text})

    async def session_video(self, video: Optional[str]) -> None:
        """Send recorded session video to the UI."""
        await self.send({"type": "session_video", "video": video})

    async def screenshot(self, screenshot: Optional[str]) -> None:
        """Send a standalone screenshot update to the UI."""
        await self.send({"type": "screenshot", "screenshot": screenshot})
