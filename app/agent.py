from __future__ import annotations

import asyncio
import logging
import os
from typing import Dict, Optional

from fastapi import WebSocket

from .browser import BrowserController
from .config import AppConfig, get_config
from .session_worker import SessionWorker

LOGGER = logging.getLogger(__name__)


class AgentManager:
    """Track websocket sessions, keeping Gemini turns isolated while sharing the browser."""

    def __init__(self, config: Optional[AppConfig] = None) -> None:
        self.browser = BrowserController()
        self._config = config or get_config()
        self.sessions: Dict[str, SessionWorker] = {}

    async def register(self, session_id: str, websocket: WebSocket) -> SessionWorker:
        LOGGER.debug("Registering session %s (waiting for browser startup)", session_id)
        session = self._create_session(session_id, websocket)
        self.sessions[session_id] = session

        await self.browser.ensure_started()
        LOGGER.debug("Browser ready for session %s", session_id)
        await session.send_system(
            "info",
            "Browser session ready. You can interact with the window directly.",
        )
        return session

    async def unregister(self, session_id: str) -> None:
        session = self.sessions.pop(session_id, None)
        if session:
            await session.close()

    async def handle_user_message(self, session_id: str, text: str) -> None:
        session = self.sessions.get(session_id)
        if not session:
            raise RuntimeError("Session not found")
        await session.enqueue_user_message(text)

    async def handle_confirmation(
        self,
        session_id: str,
        action_id: str,
        confirmed: bool,
    ) -> None:
        session = self.sessions.get(session_id)
        if session:
            await session.handle_confirmation(action_id, confirmed)

    async def shutdown(self) -> None:
        """Close active sessions and release the shared browser."""

        sessions = list(self.sessions.values())
        self.sessions.clear()

        if sessions:
            await asyncio.gather(*(session.close() for session in sessions), return_exceptions=True)

        await self.browser.close()

    def _create_session(self, session_id: str, websocket: WebSocket) -> SessionWorker:
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "GEMINI_API_KEY environment variable is required to use the Gemini API."
            )

        return SessionWorker(
            session_id=session_id,
            websocket=websocket,
            browser=self.browser,
            config=self._config,
            api_key=api_key,
        )
