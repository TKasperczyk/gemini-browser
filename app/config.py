from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional, Sequence

from google.genai import types

LOGGER = logging.getLogger(__name__)

DEFAULT_MODEL_NAME = "gemini-2.5-computer-use-preview-10-2025"

_SAFETY_CATEGORIES = (
    types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
    types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
    types.HarmCategory.HARM_CATEGORY_HARASSMENT,
    types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
    types.HarmCategory.HARM_CATEGORY_CIVIC_INTEGRITY,
)


AGENT_SYSTEM_PROMPT = """
You are assisting a human user by operating a shared desktop browser.
- Execute only the task described in the most recent user message.
- As soon as the task is fulfilled, or if you are blocked (for example by CAPTCHAs, login walls, or missing information), stop calling tools and reply with a concise text update asking the user what to do next.
- Never continue exploring or switching tasks on your own once you have completed the request or hit a blocker.
- Do not make assumptions about new goals; wait for explicit instructions.
- When a link opens in a new tab, you will be automatically switched to that new tab. The action response will inform you with "tab_switched": true.
- When in a new tab, you cannot use "go_back" to return to the previous page - you would need to close the current tab and return to the previous one.
- Pay attention to tab switches in action responses to understand your current browsing context.
""".strip()


@dataclass(frozen=True)
class BrowserSettings:
    viewport_width: int
    viewport_height: int
    user_data_dir: Path
    downloads_dir: Path
    startup_delay: float
    tab_activation_delay: float
    tab_close_delay: float


@dataclass(frozen=True)
class ActionPolicy:
    """Timing knobs that individual actions can follow."""

    default_settle_delay: float
    navigation_settle_delay: float
    scroll_pause: float
    drag_prehold_delay: float
    drag_posthold_delay: float
    wait_action_duration: float


@dataclass(frozen=True)
class AgentSettings:
    model_name: str
    turn_limit: int
    system_prompt: str
    safety_override: Sequence[types.SafetySetting]

    @property
    def has_safety_override(self) -> bool:
        return bool(self.safety_override)


@dataclass(frozen=True)
class AppConfig:
    browser: BrowserSettings
    action_policy: ActionPolicy
    agent: AgentSettings


def _as_bool(value: Optional[str]) -> Optional[bool]:
    if value is None:
        return None
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        LOGGER.warning("Invalid int for %s: %s", name, value)
        return default


def _env_float(name: str, default: float) -> float:
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        return float(value)
    except ValueError:
        LOGGER.warning("Invalid float for %s: %s", name, value)
        return default


def _resolve_safety_override() -> Sequence[types.SafetySetting]:
    disable = _as_bool(os.environ.get("GEMINI_DISABLE_SAFETY"))
    enable = _as_bool(os.environ.get("GEMINI_ENABLE_SAFETY"))

    safety_enabled = True
    if disable is not None:
        safety_enabled = not disable
    elif enable is not None:
        safety_enabled = enable

    if safety_enabled:
        return ()

    settings = []
    for category in _SAFETY_CATEGORIES:
        settings.append(
            types.SafetySetting(
                category=category,
                threshold=types.HarmBlockThreshold.OFF,
            )
        )

    LOGGER.info(
        "Safety filters disabled by request. All harm block thresholds set to OFF. "
        "If the API rejects these settings, the agent will retry with defaults. "
        "Set GEMINI_ENABLE_SAFETY=true (or unset GEMINI_DISABLE_SAFETY) to enable safety filters."
    )

    return tuple(settings)


def _build_browser_settings() -> BrowserSettings:
    width = _env_int("GEMINI_BROWSER_WIDTH", 1440)
    height = _env_int("GEMINI_BROWSER_HEIGHT", 900)
    user_data_dir = os.environ.get("GEMINI_BROWSER_PROFILE")
    downloads_dir = os.environ.get("GEMINI_BROWSER_DOWNLOADS")

    startup_delay = _env_float("GEMINI_BROWSER_STARTUP_DELAY", 0.3)
    tab_activation_delay = _env_float("GEMINI_BROWSER_TAB_ACTIVATION_DELAY", 0.5)
    tab_close_delay = _env_float("GEMINI_BROWSER_TAB_CLOSE_DELAY", 0.3)

    user_data_path = Path(user_data_dir) if user_data_dir else Path.home() / ".gemini-browser" / "profile"
    downloads_path = Path(downloads_dir) if downloads_dir else Path.home() / "Downloads" / "gemini-browser"

    return BrowserSettings(
        viewport_width=width,
        viewport_height=height,
        user_data_dir=user_data_path,
        downloads_dir=downloads_path,
        startup_delay=startup_delay,
        tab_activation_delay=tab_activation_delay,
        tab_close_delay=tab_close_delay,
    )


def _build_action_policy() -> ActionPolicy:
    default_delay = _env_float("GEMINI_ACTION_DELAY", 2.0)
    navigation_delay = _env_float("GEMINI_NAVIGATION_DELAY", default_delay)
    scroll_pause = _env_float("GEMINI_SCROLL_PAUSE", 0.5)
    drag_prehold = _env_float("GEMINI_DRAG_PREHOLD_DELAY", 0.1)
    drag_posthold = _env_float("GEMINI_DRAG_POSTHOLD_DELAY", 0.1)
    wait_duration = _env_float("GEMINI_WAIT_ACTION_DURATION", 5.0)

    return ActionPolicy(
        default_settle_delay=default_delay,
        navigation_settle_delay=navigation_delay,
        scroll_pause=scroll_pause,
        drag_prehold_delay=drag_prehold,
        drag_posthold_delay=drag_posthold,
        wait_action_duration=wait_duration,
    )


def _build_agent_settings() -> AgentSettings:
    model_name = os.environ.get("GEMINI_MODEL_NAME", DEFAULT_MODEL_NAME)
    turn_limit = _env_int("GEMINI_TURN_LIMIT", 1000)
    safety_override = _resolve_safety_override()

    return AgentSettings(
        model_name=model_name,
        turn_limit=turn_limit,
        system_prompt=AGENT_SYSTEM_PROMPT,
        safety_override=safety_override,
    )


@lru_cache()
def get_config() -> AppConfig:
    browser = _build_browser_settings()
    action_policy = _build_action_policy()
    agent = _build_agent_settings()
    return AppConfig(
        browser=browser,
        action_policy=action_policy,
        agent=agent,
    )
