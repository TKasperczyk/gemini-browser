from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from typing import Optional, Tuple

from fastapi import WebSocket
from google import genai
from google.genai import errors, types

from .action_runner import ActionOutcome, ActionRequest, ActionRunner
from .actions import ActionExecutor
from .browser import BrowserController
from .broadcaster import WebSocketBroadcaster
from .confirmation import ConfirmationCoordinator
from .config import AppConfig
from .gemini_service import GeminiService
from .history import ConversationHistory

LOGGER = logging.getLogger(__name__)


class SessionWorker:
    """Own a websocket session, feeding Gemini responses back to the user and browser."""

    def __init__(
        self,
        session_id: str,
        websocket: WebSocket,
        browser: BrowserController,
        config: AppConfig,
        api_key: str,
    ) -> None:
        self.session_id = session_id
        self._browser = browser
        self._config = config

        self._broadcaster = WebSocketBroadcaster(websocket)
        self._confirmation = ConfirmationCoordinator(self._broadcaster)
        history = ConversationHistory(session_id)
        client = genai.Client(api_key=api_key)
        self._gemini = GeminiService(
            settings=config.agent,
            history=history,
            client=client,
        )

        executor = ActionExecutor(browser=browser, policy=config.action_policy)
        self._action_runner = ActionRunner(browser=browser, executor=executor)

        self._queue: asyncio.Queue[Tuple[str, Optional[str]]] = asyncio.Queue()
        # Spinning the event loop separately keeps websocket reads responsive when Gemini is busy.
        self._loop_task = asyncio.create_task(self._event_loop())
        self._current_turn: Optional[asyncio.Task[None]] = None

        self._interrupt_requested = False
        self._shutdown = False
        self._pending_function_calls: list[str] = []

    async def enqueue_user_message(self, text: str) -> None:
        await self._queue.put(("message", text))

    async def handle_confirmation(self, action_id: str, confirmed: bool) -> None:
        await self._confirmation.resolve(action_id, confirmed)

    async def close(self) -> None:
        await self._queue.put(("shutdown", None))
        await self._confirmation.cancel_all()
        if self._loop_task:
            await self._loop_task

    async def send_system(self, level: str, text: str) -> None:
        await self._broadcaster.system(level, text)

    async def _event_loop(self) -> None:
        while True:
            event, payload = await self._queue.get()
            if event == "shutdown":
                await self._handle_shutdown()
                break
            if event == "message" and payload is not None:
                await self._handle_user_message(payload)

    async def _handle_user_message(self, text: str) -> None:
        await self._interrupt_current_turn()
        task = asyncio.create_task(self._run_turn(text))
        self._register_turn_task(task)

    async def _run_turn(self, text: str) -> None:
        self._interrupt_requested = False
        try:
            await self._broadcaster.message("user", text)
            capture = await self._browser.capture_viewport()
            if capture.restart_note:
                await self._broadcaster.system("warning", capture.restart_note)
            self._gemini.record_user_turn(text, capture.data)

            async with self._status_scope("agent_thinking"):
                await self._run_turn_loop()
        except asyncio.CancelledError:
            await self._handle_cancelled_turn()
            raise
        except errors.ServerError as exc:
            await self._handle_server_error(exc)
        except Exception as exc:
            await self._handle_unexpected_error(exc)
        finally:
            self._interrupt_requested = False

    async def _run_turn_loop(self) -> None:
        include_safety_override = self._config.agent.has_safety_override

        for turn_index in range(self._config.agent.turn_limit):
            self._clear_pending_function_calls()
            if self._interrupt_requested:
                await self._handle_interrupt()
                return

            gemini_response = await self._gemini.generate_response(include_safety_override)
            include_safety_override = gemini_response.include_safety_override
            response = gemini_response.response
            candidates: list[types.Candidate] = list(response.candidates or [])

            self._gemini.summarize_candidates(
                self.session_id,
                turn_index,
                candidates,
                response.prompt_feedback,
            )

            candidate = self._first_candidate_with_content(candidates)
            if not candidate:
                await self._notify_no_candidates(response)
                return

            texts, function_calls = self._extract_candidate_parts(candidate)

            if texts:
                await self._broadcaster.message("agent", "\n".join(texts))

            self._gemini.record_candidate(candidate)

            if not function_calls:
                self._clear_pending_function_calls()
                return

            self._register_pending_function_calls(function_calls)
            responses: list[types.FunctionResponse] = []
            executed_actions = False
            async for outcome in self._action_runner.run(
                function_calls,
                confirmation_handler=self._confirmation.request,
                before_execute=self._on_action_start,
                outcome_sink=self._broadcast_action_result,
            ):
                executed_actions = True
                responses.append(outcome.to_function_response())

            if not executed_actions:
                self._flush_pending_function_calls("Action execution stopped before any responses were produced.")
                return

            self._gemini.record_function_responses(responses)
            self._clear_pending_function_calls()

        await self._handle_turn_limit_reached()

    def _register_turn_task(self, task: asyncio.Task[None]) -> None:
        self._current_turn = task
        task.add_done_callback(self._on_turn_done)

    def _on_turn_done(self, task: asyncio.Task[None]) -> None:
        if self._current_turn is task:
            self._current_turn = None
        if task.cancelled():
            return
        try:
            exc = task.exception()
        except asyncio.CancelledError:  # pragma: no cover - defensive
            return
        if exc:
            LOGGER.error(
                "Turn task ended with error in session %s: %s",
                self.session_id,
                exc,
            )

    async def _interrupt_current_turn(self) -> None:
        task = self._current_turn
        if not task or task.done():
            self._current_turn = None
            return

        if not self._shutdown:
            self._interrupt_requested = True

        self._current_turn = None
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    async def _handle_shutdown(self) -> None:
        self._shutdown = True
        await self._interrupt_current_turn()

    async def _handle_interrupt(self) -> None:
        LOGGER.info("Session %s interrupted mid-turn", self.session_id)
        self._interrupt_requested = False
        self._flush_pending_function_calls("Conversation interrupted before action completed.")
        await self._broadcaster.system(
            "info",
            "Turn cancelled because a new instruction arrived before Gemini finished acting.",
        )

    async def _handle_server_error(self, exc: errors.ServerError) -> None:
        status_code = getattr(exc, "status_code", None)
        self._flush_pending_function_calls("Agent reported an upstream error before completing actions.")
        if status_code == 500:
            LOGGER.error("Gemini internal error bubbled to worker: %s", exc)
            await self._broadcaster.system(
                "error",
                f"Gemini returned HTTP 500 during a tool call. Check the FastAPI logs for session {self.session_id}.",
            )
        else:
            LOGGER.exception("Gemini server error: %s", exc)
            await self._broadcaster.system(
                "error",
                f"Gemini server error ({status_code or 'unknown status'}): {exc}",
            )
        await self._set_idle()

    async def _handle_unexpected_error(self, exc: Exception) -> None:
        LOGGER.exception("Error handling user message: %s", exc)
        self._flush_pending_function_calls("Agent terminated unexpectedly before completing actions.")
        await self._broadcaster.system(
            "error",
            f"Unexpected failure in session {self.session_id}: {exc.__class__.__name__}: {exc}",
        )
        await self._set_idle()

    async def _handle_cancelled_turn(self) -> None:
        LOGGER.info("Turn execution cancelled for session %s", self.session_id)
        await self._handle_interrupt()

    async def _notify_no_candidates(self, response: types.GenerateContentResponse) -> None:
        await self._broadcaster.system("error", "Gemini returned no candidates.")
        message = self._gemini.build_no_candidate_message(response)
        await self._broadcaster.message("agent", message)

    async def _handle_turn_limit_reached(self) -> None:
        self._flush_pending_function_calls("Turn limit reached before action completed.")
        await self._broadcaster.system(
            "warning",
            f"Turn limit of {self._config.agent.turn_limit} reached before the agent finished.",
        )

    async def _on_action_start(self, request: ActionRequest) -> None:
        await self._broadcaster.action(request.action_id, request.name, request.args)

    async def _broadcast_action_result(self, outcome: ActionOutcome) -> None:
        if outcome.screenshot.restart_note:
            await self._broadcaster.system("warning", outcome.screenshot.restart_note)

        await self._broadcaster.action_result(**outcome.broadcast_payload())

    async def _set_idle(self) -> None:
        await self._broadcaster.status("idle")

    @asynccontextmanager
    async def _status_scope(self, status: str):
        await self._broadcaster.status(status)
        try:
            yield
        finally:
            await self._set_idle()

    @staticmethod
    def _first_candidate_with_content(
        candidates: list[types.Candidate],
    ) -> Optional[types.Candidate]:
        for candidate in candidates:
            if candidate.content and getattr(candidate.content, "parts", None):
                return candidate
        return None

    @staticmethod
    def _extract_candidate_parts(
        candidate: types.Candidate,
    ) -> Tuple[list[str], list[types.FunctionCall]]:
        texts: list[str] = []
        function_calls: list[types.FunctionCall] = []

        if not candidate.content or not getattr(candidate.content, "parts", None):
            return texts, function_calls

        for part in candidate.content.parts or []:
            if getattr(part, "text", None):
                text = part.text or ""
                if text:
                    texts.append(text)
            elif part.function_call:
                function_calls.append(part.function_call)

        return texts, function_calls

    def _register_pending_function_calls(self, function_calls: list[types.FunctionCall]) -> None:
        self._pending_function_calls = [
            call.name for call in function_calls if getattr(call, "name", None)
        ]

    def _clear_pending_function_calls(self) -> None:
        self._pending_function_calls.clear()

    def _flush_pending_function_calls(self, reason: str) -> None:
        if not self._pending_function_calls:
            return
        responses = [
            types.FunctionResponse(
                name=name,
                response={"error": reason},
            )
            for name in self._pending_function_calls
        ]
        self._gemini.record_function_responses(responses)
        self._clear_pending_function_calls()
