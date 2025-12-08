from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, Optional, Sequence

from google.genai import types

from .actions import ActionExecutionError, ActionExecutor, ActionResult
from .browser import BrowserController, ScreenshotCapture
from .utils import encode_png
from .video_recorder import VideoCapture


@dataclass(frozen=True)
class ActionConfirmation:
    explanation: Optional[str] = None


@dataclass(frozen=True)
class ActionRequest:
    """Normalized Gemini function call with per-invocation metadata such as IDs."""

    name: str
    args: Dict[str, Any]
    action_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    safety_acknowledgement: Optional[str] = None
    confirmation: Optional[ActionConfirmation] = None


@dataclass
class ActionOutcome:
    """Concrete action result paired with captured UI state for Gemini's follow-up."""

    request: ActionRequest
    success: bool
    payload: Dict[str, Any]
    error: Optional[str]
    screenshot: ScreenshotCapture
    tab_switched: bool = False
    confirmation_acknowledged: bool = False
    video: Optional[VideoCapture] = None

    def to_function_response(self, *, video_file: Optional[types.File] = None) -> types.FunctionResponse:
        """Translate the outcome to a Gemini SDK response object."""

        response_payload: Dict[str, Any] = dict(self.payload)
        if self.confirmation_acknowledged and self.request.safety_acknowledgement:
            response_payload.setdefault("safety_acknowledgement", self.request.safety_acknowledgement)
        response_payload.setdefault("url", getattr(self.screenshot.page, "url", ""))
        if self.tab_switched:
            response_payload.setdefault("tab_switched", True)
        parts = [
            types.FunctionResponsePart(
                inline_data=types.FunctionResponseBlob(
                    mime_type="image/png",
                    data=self.screenshot.data,
                )
            )
        ]

        if video_file:
            parts.append(
                types.FunctionResponsePart(
                    file_data=types.FunctionResponseFileData(
                        file_uri=video_file.uri,
                        mime_type=video_file.mime_type or "video/webm",
                    )
                )
            )

        return types.FunctionResponse(
            name=self.request.name,
            response=response_payload,
            parts=parts,
        )

    def broadcast_payload(self) -> Dict[str, Any]:
        """Snapshot of the outcome suitable for UI broadcasting."""
        return {
            "action_id": self.request.action_id,
            "success": self.success,
            "error": self.error,
            "url": self.payload.get("url"),
            "screenshot": encode_png(self.screenshot.data),
        }


class ActionRunner:
    """Sequentially execute Gemini function calls and annotate failures with context."""

    def __init__(
        self,
        browser: BrowserController,
        executor: Optional[ActionExecutor] = None,
        outcome_sink: Optional[Callable[[ActionOutcome], Awaitable[None]]] = None,
    ) -> None:
        self._browser = browser
        self._executor = executor or ActionExecutor(browser)
        self._outcome_sink = outcome_sink

    async def run(
        self,
        function_calls: Sequence[types.FunctionCall],
        *,
        confirmation_handler: Optional[Callable[[ActionRequest], Awaitable[bool]]] = None,
        before_execute: Optional[Callable[[ActionRequest], Awaitable[None]]] = None,
        outcome_sink: Optional[Callable[[ActionOutcome], Awaitable[None]]] = None,
    ) -> AsyncIterator[ActionOutcome]:
        if not function_calls:
            return

        for call in function_calls:
            name = call.name or ""
            if not name:
                raise ActionExecutionError("Function call missing name")
            outcome = await self._run_single(
                call,
                name,
                before_execute,
                confirmation_handler,
                outcome_sink,
            )
            yield outcome

    async def _run_single(
        self,
        call: types.FunctionCall,
        name: str,
        before_execute: Optional[Callable[[ActionRequest], Awaitable[None]]],
        confirmation_handler: Optional[Callable[[ActionRequest], Awaitable[bool]]],
        outcome_sink: Optional[Callable[[ActionOutcome], Awaitable[None]]],
    ) -> ActionOutcome:
        args: Dict[str, Any] = dict(call.args or {})
        request = self._build_request(name, args)
        confirmation_granted = False

        if request.confirmation:
            if confirmation_handler:
                confirmation_granted = await confirmation_handler(request)
                if not confirmation_granted:
                    outcome = await self._build_denied_outcome(request, "Action denied by user")
                    await self._notify_outcome(outcome, outcome_sink)
                    return outcome
            else:
                confirmation_granted = True

        if before_execute:
            await before_execute(request)

        try:
            result: ActionResult = await self._executor.run(name, args)
            payload = dict(result.payload)
            success = result.error is None
            error = result.error
            video = result.video
            if error and "error" not in payload:
                payload["error"] = error
        except ActionExecutionError as exc:
            payload = {"error": str(exc)}
            success = False
            error = str(exc)
            video = None

        outcome = await self._build_outcome(
            request,
            payload=payload,
            success=success,
            error=error,
            confirmation_acknowledged=confirmation_granted,
            video=video,
        )
        await self._notify_outcome(outcome, outcome_sink)
        return outcome

    async def _notify_outcome(
        self,
        outcome: ActionOutcome,
        outcome_sink: Optional[Callable[[ActionOutcome], Awaitable[None]]],
    ) -> None:
        sink = outcome_sink or self._outcome_sink
        if sink:
            await sink(outcome)

    def _build_request(self, name: str, args: Dict[str, Any]) -> ActionRequest:
        safety_decision: Optional[Dict[str, Any]] = args.pop("safety_decision", None)  # type: ignore[assignment]
        acknowledgement = None
        confirmation: Optional[ActionConfirmation] = None
        if safety_decision:
            decision = str(safety_decision.get("decision", "")).strip().lower()
            if decision == "require_confirmation":
                acknowledgement = "true"
                explanation_value = safety_decision.get("explanation")
                explanation_text: Optional[str] = None
                if explanation_value is not None:
                    candidate = str(explanation_value).strip()
                    if candidate:
                        explanation_text = candidate
                confirmation = ActionConfirmation(
                    explanation=explanation_text,
                )
        return ActionRequest(
            name=name,
            args=args,
            safety_acknowledgement=acknowledgement,
            confirmation=confirmation,
        )

    async def _build_denied_outcome(self, request: ActionRequest, reason: str) -> ActionOutcome:
        return await self._build_outcome(
            request,
            payload={"error": reason},
            success=False,
            error=reason,
            confirmation_acknowledged=False,
            check_tab_switch=False,
        )

    async def _build_outcome(
        self,
        request: ActionRequest,
        *,
        payload: Dict[str, Any],
        success: bool,
        error: Optional[str],
        confirmation_acknowledged: bool,
        check_tab_switch: bool = True,
        video: Optional[VideoCapture] = None,
    ) -> ActionOutcome:
        data = dict(payload)
        tab_switched = False
        if check_tab_switch:
            tab_switched = self._browser.check_and_clear_tab_switch()
            if tab_switched:
                note = (
                    "Action opened a new tab. You are now viewing the new tab. "
                    "To return to the previous page, you would need to close this tab or use browser navigation."
                )
                data["tab_switched"] = True
                data["note"] = self._merge_note(data.get("note"), note)

        screenshot = await self._capture_screenshot()
        if screenshot.restart_note:
            data["note"] = self._merge_note(data.get("note"), screenshot.restart_note)

        data.setdefault("url", getattr(screenshot.page, "url", ""))

        return ActionOutcome(
            request=request,
            success=success,
            payload=data,
            error=error,
            screenshot=screenshot,
            tab_switched=tab_switched,
            confirmation_acknowledged=confirmation_acknowledged,
            video=video,
        )

    async def _capture_screenshot(self) -> ScreenshotCapture:
        try:
            return await self._browser.capture_viewport()
        except Exception as exc:
            raise ActionExecutionError(f"Unable to capture screenshot: {exc}") from exc

    @staticmethod
    def _merge_note(existing: Optional[str], addition: str) -> str:
        parts = [part.strip() for part in (existing or "", addition) if part and part.strip()]
        return " ".join(parts)
