from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

import yaml
from google.genai import types

LOGGER = logging.getLogger(__name__)

# Configuration file path
CONFIG_DIR = Path(__file__).parent.parent / "config"
CONFIG_FILE = CONFIG_DIR / "config.yaml"

# Default values (used when config file is missing or values are not set)
DEFAULTS: Dict[str, Any] = {
    "agent": {
        "model_name": "gemini-3-pro-preview",
        "turn_limit": 1000,
        "api_timeout": 60.0,
        "thinking_level": "low",
    },
    "browser": {
        "viewport_width": 1440,
        "viewport_height": 900,
        "startup_delay": 0.3,
        "tab_activation_delay": 0.5,
        "tab_close_delay": 0.3,
    },
    "video": {
        "enabled": True,
        "max_frames": 1200,
        "encoding_target_frames": 1440,
        "max_size_mb": 20,
        "upload_poll_timeout": 30,
        "upload_poll_interval": 0.5,
    },
    "action_policy": {
        "default_settle_delay": 2.0,
        "scroll_pause": 0.5,
        "drag_prehold_delay": 0.1,
        "drag_posthold_delay": 0.1,
        "wait_action_duration": 5.0,
    },
    "ui": {
        "max_screenshot_history": 50,
    },
    "system_prompt": (
        "You are a browser automation assistant. Execute user tasks by calling browser "
        "control functions. Coordinates are raw pixels in the current viewport "
        "({viewport_width}x{viewport_height}, origin at top-left)."
    ),
}


def _load_config_file() -> Dict[str, Any]:
    """Load configuration from YAML file."""
    if not CONFIG_FILE.exists():
        LOGGER.warning("Config file not found at %s, using defaults", CONFIG_FILE)
        return {}

    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f) or {}
            LOGGER.info("Loaded configuration from %s", CONFIG_FILE)
            return config
    except Exception as exc:
        LOGGER.error("Failed to load config from %s: %s", CONFIG_FILE, exc)
        return {}


def _get_nested(config: Dict[str, Any], *keys: str, default: Any = None) -> Any:
    """Get a nested value from config dict, returning default if not found."""
    value = config
    for key in keys:
        if not isinstance(value, dict):
            return default
        value = value.get(key)
        if value is None:
            return default
    return value


def _get_default(*keys: str) -> Any:
    """Get default value for a config key."""
    return _get_nested(DEFAULTS, *keys)


# =============================================================================
# Exported Constants (loaded from config, used by other modules)
# =============================================================================

@lru_cache()
def _cached_config() -> Dict[str, Any]:
    """Cache the loaded config file."""
    return _load_config_file()


def _cfg(*keys: str) -> Any:
    """Get config value with fallback to defaults."""
    value = _get_nested(_cached_config(), *keys)
    if value is None:
        return _get_default(*keys)
    return value


# Make these module-level for backwards compatibility with imports like:
# from .config import MAX_VIDEO_FRAMES
def _init_module_constants() -> None:
    """Initialize module-level constants from config."""
    global MAX_VIDEO_FRAMES, MAX_VIDEO_BYTES_FOR_UI, VIDEO_ENCODING_TARGET_FRAMES
    global GEMINI_CALL_TIMEOUT, VIDEO_UPLOAD_POLL_TIMEOUT, VIDEO_UPLOAD_POLL_INTERVAL
    global MAX_SCREENSHOT_HISTORY

    cfg = _cached_config()

    MAX_VIDEO_FRAMES = _get_nested(cfg, "video", "max_frames") or DEFAULTS["video"]["max_frames"]
    max_size_mb = _get_nested(cfg, "video", "max_size_mb") or DEFAULTS["video"]["max_size_mb"]
    MAX_VIDEO_BYTES_FOR_UI = max_size_mb * 1024 * 1024
    VIDEO_ENCODING_TARGET_FRAMES = _get_nested(cfg, "video", "encoding_target_frames") or DEFAULTS["video"]["encoding_target_frames"]

    GEMINI_CALL_TIMEOUT = _get_nested(cfg, "agent", "api_timeout") or DEFAULTS["agent"]["api_timeout"]
    VIDEO_UPLOAD_POLL_TIMEOUT = _get_nested(cfg, "video", "upload_poll_timeout") or DEFAULTS["video"]["upload_poll_timeout"]
    VIDEO_UPLOAD_POLL_INTERVAL = _get_nested(cfg, "video", "upload_poll_interval") or DEFAULTS["video"]["upload_poll_interval"]

    MAX_SCREENSHOT_HISTORY = _get_nested(cfg, "ui", "max_screenshot_history") or DEFAULTS["ui"]["max_screenshot_history"]


# Initialize on module load
MAX_VIDEO_FRAMES: int = 1200
MAX_VIDEO_BYTES_FOR_UI: int = 20 * 1024 * 1024
VIDEO_ENCODING_TARGET_FRAMES: int = 600
GEMINI_CALL_TIMEOUT: float = 60.0
VIDEO_UPLOAD_POLL_TIMEOUT: int = 30
VIDEO_UPLOAD_POLL_INTERVAL: float = 0.5
MAX_SCREENSHOT_HISTORY: int = 50

_init_module_constants()


# =============================================================================
# Dataclasses
# =============================================================================

@dataclass(frozen=True)
class BrowserSettings:
    viewport_width: int
    viewport_height: int
    user_data_dir: Path
    downloads_dir: Path
    startup_delay: float
    tab_activation_delay: float
    tab_close_delay: float
    video_recording_enabled: bool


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
    thinking_level: str  # "none", "low", "medium", "high"

    @property
    def has_safety_override(self) -> bool:
        return bool(self.safety_override)


@dataclass(frozen=True)
class AppConfig:
    browser: BrowserSettings
    action_policy: ActionPolicy
    agent: AgentSettings


# =============================================================================
# Helper Functions
# =============================================================================

def _as_bool(value: Optional[str]) -> Optional[bool]:
    """Parse a string as a boolean."""
    if value is None:
        return None
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_or_cfg(env_name: str, *cfg_keys: str, type_: type = str) -> Any:
    """Get value from environment variable or config file.

    Environment variables take precedence over config file values.
    """
    env_value = os.environ.get(env_name)
    if env_value is not None:
        try:
            if type_ == bool:
                return _as_bool(env_value)
            return type_(env_value)
        except (ValueError, TypeError):
            LOGGER.warning("Invalid %s value for %s: %s", type_.__name__, env_name, env_value)

    cfg_value = _cfg(*cfg_keys)
    if cfg_value is not None:
        return cfg_value

    return _get_default(*cfg_keys)


def _resolve_safety_override() -> Sequence[types.SafetySetting]:
    """Build safety settings with BLOCK_NONE for all categories.

    For browser automation, we need permissive settings to avoid false positives
    when interacting with various web content.
    """
    settings = [
        types.SafetySetting(category="HARM_CATEGORY_HARASSMENT", threshold="BLOCK_NONE"),
        types.SafetySetting(category="HARM_CATEGORY_HATE_SPEECH", threshold="BLOCK_NONE"),
        types.SafetySetting(category="HARM_CATEGORY_SEXUALLY_EXPLICIT", threshold="BLOCK_NONE"),
        types.SafetySetting(category="HARM_CATEGORY_DANGEROUS_CONTENT", threshold="BLOCK_NONE"),
    ]
    LOGGER.info("Safety settings: BLOCK_NONE for all categories")
    return tuple(settings)


def _apply_viewport_to_prompt(prompt: str, browser: BrowserSettings) -> str:
    """Inject viewport dimensions into the system prompt."""
    width, height = browser.viewport_width, browser.viewport_height
    has_placeholders = "{viewport_width}" in prompt or "{viewport_height}" in prompt

    formatted_prompt = prompt
    if has_placeholders:
        try:
            formatted_prompt = prompt.format(
                viewport_width=width,
                viewport_height=height,
            )
        except Exception as exc:
            LOGGER.warning("Failed to format system prompt with viewport placeholders: %s", exc)
            formatted_prompt = prompt
            has_placeholders = False

    if not has_placeholders:
        formatted_prompt = (
            f"{formatted_prompt.rstrip()}\n\n"
            f"Coordinate system: use pixel coordinates that match the viewport "
            f"({width}x{height}, origin at top-left)."
        )

    return formatted_prompt


def _load_system_prompt(browser: BrowserSettings) -> str:
    """Load system prompt from config file and inject viewport info."""
    prompt = _cfg("system_prompt")
    if prompt and isinstance(prompt, str):
        prompt = prompt.strip()
    if not prompt:
        LOGGER.warning("No system_prompt in config, using default")
        prompt = DEFAULTS["system_prompt"]
    return _apply_viewport_to_prompt(prompt, browser)


# =============================================================================
# Settings Builders
# =============================================================================

def _build_browser_settings() -> BrowserSettings:
    """Build browser settings from config and environment variables."""
    cfg = _cached_config()

    width = _env_or_cfg("GEMINI_BROWSER_WIDTH", "browser", "viewport_width", type_=int)
    height = _env_or_cfg("GEMINI_BROWSER_HEIGHT", "browser", "viewport_height", type_=int)

    # Paths: env var > config > default
    user_data_dir = os.environ.get("GEMINI_BROWSER_PROFILE")
    if not user_data_dir:
        user_data_dir = _get_nested(cfg, "browser", "user_data_dir")
    user_data_path = Path(user_data_dir) if user_data_dir else Path.home() / ".gemini-browser" / "profile"

    downloads_dir = os.environ.get("GEMINI_BROWSER_DOWNLOADS")
    if not downloads_dir:
        downloads_dir = _get_nested(cfg, "browser", "downloads_dir")
    downloads_path = Path(downloads_dir) if downloads_dir else Path.home() / "Downloads" / "gemini-browser"

    startup_delay = _env_or_cfg("GEMINI_BROWSER_STARTUP_DELAY", "browser", "startup_delay", type_=float)
    tab_activation_delay = _env_or_cfg("GEMINI_BROWSER_TAB_ACTIVATION_DELAY", "browser", "tab_activation_delay", type_=float)
    tab_close_delay = _env_or_cfg("GEMINI_BROWSER_TAB_CLOSE_DELAY", "browser", "tab_close_delay", type_=float)

    # Video recording
    video_env = os.environ.get("GEMINI_VIDEO_RECORDING")
    if video_env is not None:
        video_recording = _as_bool(video_env)
    else:
        video_recording = _get_nested(cfg, "video", "enabled")
        if video_recording is None:
            video_recording = DEFAULTS["video"]["enabled"]

    if video_recording:
        LOGGER.info("Video recording action enabled")

    return BrowserSettings(
        viewport_width=width,
        viewport_height=height,
        user_data_dir=user_data_path,
        downloads_dir=downloads_path,
        startup_delay=startup_delay,
        tab_activation_delay=tab_activation_delay,
        tab_close_delay=tab_close_delay,
        video_recording_enabled=video_recording or False,
    )


def _build_action_policy() -> ActionPolicy:
    """Build action policy from config and environment variables."""
    default_delay = _env_or_cfg("GEMINI_ACTION_DELAY", "action_policy", "default_settle_delay", type_=float)

    # Navigation delay defaults to default_settle_delay
    nav_delay_env = os.environ.get("GEMINI_NAVIGATION_DELAY")
    if nav_delay_env:
        try:
            navigation_delay = float(nav_delay_env)
        except ValueError:
            navigation_delay = default_delay
    else:
        navigation_delay = _cfg("action_policy", "navigation_settle_delay")
        if navigation_delay is None:
            navigation_delay = default_delay

    scroll_pause = _env_or_cfg("GEMINI_SCROLL_PAUSE", "action_policy", "scroll_pause", type_=float)
    drag_prehold = _env_or_cfg("GEMINI_DRAG_PREHOLD_DELAY", "action_policy", "drag_prehold_delay", type_=float)
    drag_posthold = _env_or_cfg("GEMINI_DRAG_POSTHOLD_DELAY", "action_policy", "drag_posthold_delay", type_=float)
    wait_duration = _env_or_cfg("GEMINI_WAIT_ACTION_DURATION", "action_policy", "wait_action_duration", type_=float)

    return ActionPolicy(
        default_settle_delay=default_delay,
        navigation_settle_delay=navigation_delay,
        scroll_pause=scroll_pause,
        drag_prehold_delay=drag_prehold,
        drag_posthold_delay=drag_posthold,
        wait_action_duration=wait_duration,
    )


def _build_agent_settings(browser: BrowserSettings) -> AgentSettings:
    """Build agent settings from config and environment variables."""
    model_name = _env_or_cfg("GEMINI_MODEL_NAME", "agent", "model_name", type_=str)
    turn_limit = _env_or_cfg("GEMINI_TURN_LIMIT", "agent", "turn_limit", type_=int)
    thinking_level = _env_or_cfg("GEMINI_THINKING_LEVEL", "agent", "thinking_level", type_=str)
    safety_override = _resolve_safety_override()
    system_prompt = _load_system_prompt(browser)

    return AgentSettings(
        model_name=model_name,
        turn_limit=turn_limit,
        system_prompt=system_prompt,
        safety_override=safety_override,
        thinking_level=thinking_level,
    )


# =============================================================================
# Main Config Entry Point
# =============================================================================

@lru_cache()
def get_config() -> AppConfig:
    """Get the application configuration.

    Configuration is loaded from config/config.yaml with environment variable overrides.
    This function is cached, so the config is only loaded once.
    """
    browser = _build_browser_settings()
    action_policy = _build_action_policy()
    agent = _build_agent_settings(browser)
    return AppConfig(
        browser=browser,
        action_policy=action_policy,
        agent=agent,
    )
