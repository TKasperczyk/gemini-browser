from __future__ import annotations

import asyncio
import logging
from collections import deque
from typing import Deque, Dict, Optional

from .action_runner import ActionRequest
from .broadcaster import WebSocketBroadcaster

LOGGER = logging.getLogger(__name__)


class ConfirmationCoordinator:
    """Queue confirmations one-at-a-time and resume Gemini after the user responds."""

    def __init__(self, broadcaster: WebSocketBroadcaster) -> None:
        self._broadcaster = broadcaster
        self._pending: Dict[str, asyncio.Future[bool]] = {}
        self._requests: Dict[str, ActionRequest] = {}
        self._queue: Deque[str] = deque()
        self._active_id: Optional[str] = None
        self._lock = asyncio.Lock()

    async def request(self, request: ActionRequest) -> bool:
        loop = asyncio.get_running_loop()
        future: asyncio.Future[bool] = loop.create_future()
        to_issue: Optional[ActionRequest] = None
        async with self._lock:
            self._pending[request.action_id] = future
            self._requests[request.action_id] = request
            if self._active_id is None:
                self._active_id = request.action_id
                to_issue = request
            else:
                self._queue.append(request.action_id)

        if to_issue:
            await self._issue_request(to_issue)
        return await future

    async def resolve(self, action_id: str, confirmed: bool) -> None:
        next_request: Optional[ActionRequest] = None
        async with self._lock:
            future = self._pending.pop(action_id, None)
            request = self._requests.pop(action_id, None)

            if self._active_id == action_id:
                self._active_id = None
                if self._queue:
                    next_id = self._queue.popleft()
                    self._active_id = next_id
                    next_request = self._requests.get(next_id)
            else:
                try:
                    self._queue.remove(action_id)
                except ValueError:
                    pass

        if not future:
            LOGGER.warning("No pending confirmation found for action %s", action_id)
            return

        if not future.done():
            future.set_result(confirmed)

        await self._broadcaster.confirmation_result(action_id, confirmed)

        if next_request:
            await self._issue_request(next_request)

    async def cancel_all(self) -> None:
        async with self._lock:
            futures = list(self._pending.values())
            self._pending.clear()
            self._requests.clear()
            self._queue.clear()
            self._active_id = None

        for future in futures:
            if not future.done():
                future.set_result(False)

    async def _issue_request(self, request: ActionRequest) -> None:
        explanation = request.confirmation.explanation if request.confirmation else None
        message = explanation or "Gemini requested an action that needs approval."
        await self._broadcaster.confirmation_required(
            action_id=request.action_id,
            name=request.name,
            args=request.args,
            explanation=message,
        )
