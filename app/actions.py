from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple

from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from .browser import BrowserController
from .config import ActionPolicy, get_config
from .utils import denormalize_point
from .video_recorder import VideoCapture

LOGGER = logging.getLogger(__name__)


def action_success(payload: Optional[Dict[str, Any]] = None, *, video: Optional[VideoCapture] = None) -> "ActionResult":
    return ActionResult(payload=dict(payload or {}), video=video)


def action_failure(error: str, payload: Optional[Dict[str, Any]] = None) -> "ActionResult":
    data = dict(payload or {})
    data.setdefault("error", error)
    return ActionResult(payload=data, error=error)


def action_from_payload(payload: Dict[str, Any]) -> "ActionResult":
    error = payload.get("error")
    if error:
        return action_failure(error, payload)
    return action_success(payload)


@dataclass(frozen=True)
class ActionResult:
    payload: Dict[str, Any]
    error: Optional[str] = None
    video: Optional[VideoCapture] = None

    @property
    def is_success(self) -> bool:
        return self.error is None


class ActionExecutionError(RuntimeError):
    """Base exception signalling action execution failed."""


class UnsupportedActionError(ActionExecutionError):
    """Raised when a requested action name is not registered."""


class InvalidActionArguments(ActionExecutionError):
    """Raised when the provided action arguments are invalid."""


@dataclass
class ActionContext:
    executor: "ActionExecutor"
    _page: Optional[Page]
    args: Dict[str, Any]
    _pointer_helper: Optional["PointerHelper"] = field(init=False, default=None, repr=False)
    _keyboard_helper: Optional["KeyboardHelper"] = field(init=False, default=None, repr=False)

    @property
    def browser(self) -> BrowserController:
        return self.executor._browser

    @property
    def policy(self) -> ActionPolicy:
        return self.executor._policy

    @property
    def page(self) -> Page:
        if not self._page:
            raise RuntimeError("Action requires an active page but none was provided.")
        return self._page

    def has_page(self) -> bool:
        return self._page is not None

    @property
    def pointer(self) -> "PointerHelper":
        if not self.has_page():
            raise RuntimeError("Pointer operations require an active page.")
        if not self._pointer_helper:
            self._pointer_helper = PointerHelper(self)
        return self._pointer_helper

    @property
    def keyboard(self) -> "KeyboardHelper":
        if not self.has_page():
            raise RuntimeError("Keyboard operations require an active page.")
        if not self._keyboard_helper:
            self._keyboard_helper = KeyboardHelper(self.page)
        return self._keyboard_helper

    def point(self, prefix: str = "") -> Tuple[int, int]:
        return self.executor._point(self.args, prefix)

    def require(self, key: str, message: str) -> Any:
        return self.executor._require(self.args, key, message)

    async def after(self, *, delay: Optional[float] = None) -> None:
        if not self.has_page():
            return
        settle_delay = self.executor._policy.default_settle_delay if delay is None else delay
        await self.executor._settle(self.page, delay=settle_delay)


class PointerHelper:
    """Bundle shared pointer gestures across actions."""

    def __init__(self, context: ActionContext) -> None:
        self._context = context

    @property
    def policy(self) -> ActionPolicy:
        return self._context.policy

    @property
    def page(self) -> Page:
        return self._context.page

    async def move(self, x: int, y: int) -> None:
        await self.page.mouse.move(x, y)

    async def click(self, x: int, y: int) -> None:
        await self.move(x, y)
        await self.page.mouse.click(x, y)

    async def scroll(self, delta_x: int, delta_y: int) -> None:
        await self.page.mouse.wheel(delta_x, delta_y)
        await asyncio.sleep(self.policy.scroll_pause)

    async def drag(self, start: Tuple[int, int], destination: Tuple[int, int]) -> None:
        await self.move(*start)
        await asyncio.sleep(self.policy.drag_prehold_delay)
        await self.page.mouse.down()
        await self.page.mouse.move(*destination, steps=20)
        await asyncio.sleep(self.policy.drag_posthold_delay)
        await self.page.mouse.up()


class KeyboardHelper:
    """Shared keyboard utilities for text-entry actions."""

    def __init__(self, page: Page) -> None:
        self._page = page

    async def clear_field(self) -> None:
        await self._page.keyboard.press("ControlOrMeta+A")
        await self._page.keyboard.press("Delete")

    async def type_text(self, text: str) -> None:
        if text:
            await self._page.keyboard.type(text)

    async def press(self, keys: str) -> None:
        await self._page.keyboard.press(keys)


@dataclass(frozen=True)
class BrowserAction:
    """Describe a runnable action and how to acquire its execution context."""

    name: str
    handler: Callable[[ActionContext], Awaitable[ActionResult]]
    requires_page: bool = True

    async def execute(self, executor: "ActionExecutor", args: Dict[str, Any]) -> ActionResult:
        context = await executor._build_context(args, requires_page=self.requires_page)
        return await self.handler(context)


class ActionRegistry:
    """Store the set of available actions and provide lookup helpers."""

    def __init__(self) -> None:
        self._actions: Dict[str, BrowserAction] = {}

    def register(self, action: BrowserAction) -> None:
        if action.name in self._actions:
            raise ValueError(f"Action {action.name} already registered")
        self._actions[action.name] = action

    def get(self, name: str) -> Optional[BrowserAction]:
        return self._actions.get(name)


class ActionExecutor:
    """Translate Gemini function calls into Playwright operations."""

    def __init__(self, browser: BrowserController, policy: Optional[ActionPolicy] = None):
        self._browser = browser
        self._policy = policy or get_config().action_policy
        self._registry = ActionRegistry()
        self._register_builtin_actions()

    async def run(self, name: str, args: Dict[str, Any]) -> ActionResult:
        action = self._registry.get(name)
        if not action:
            raise UnsupportedActionError(f"Unsupported action: {name}")

        try:
            return await action.execute(self, dict(args or {}))
        except ActionExecutionError:
            raise
        except Exception as exc:
            raise ActionExecutionError(f"Action {name} failed: {exc}") from exc

    def _register_builtin_actions(self) -> None:
        from .builtin_actions import builtin_actions

        for action in builtin_actions():
            self._registry.register(action)

    async def _build_context(self, args: Dict[str, Any], *, requires_page: bool) -> ActionContext:
        page: Optional[Page] = None
        if requires_page:
            page = await self._browser.ensure_started()
        return ActionContext(executor=self, _page=page, args=dict(args or {}))

    def _point(self, args: Dict[str, Any], prefix: str = "") -> tuple[int, int]:
        return denormalize_point(
            args.get(f"{prefix}x", 0),
            args.get(f"{prefix}y", 0),
            self._browser.viewport,
        )

    async def _settle(self, page: Page, *, delay: float = 2.0) -> None:
        try:
            await page.wait_for_load_state(timeout=5000)
        except PlaywrightTimeoutError:
            LOGGER.debug("Timed out waiting for load state; continuing anyway")
        await asyncio.sleep(delay)

    def _require(self, args: Dict[str, Any], key: str, message: str) -> Any:
        value = args.get(key)
        if value in (None, "", []):
            raise InvalidActionArguments(message)
        return value
