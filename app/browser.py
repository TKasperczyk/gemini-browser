from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Coroutine, Optional

from playwright.async_api import BrowserContext, Download, Page, async_playwright

from .config import BrowserSettings, get_config
from .downloads import DownloadManager
from .video_recorder import VideoCapture, VideoRecordingManager

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScreenshotCapture:
    """Screenshot payload returned to callers."""

    data: bytes
    page: Page
    restart_note: Optional[str] = None


class BrowserController:
    """Coordinate Playwright lifecycle details that Gemini sessions shouldn't worry about."""

    def __init__(self, settings: Optional[BrowserSettings] = None) -> None:
        cfg = settings or get_config().browser
        self._viewport = (cfg.viewport_width, cfg.viewport_height)
        self._user_data_dir = Path(cfg.user_data_dir)
        self._downloads_dir = Path(cfg.downloads_dir)
        self._startup_delay = cfg.startup_delay
        self._tab_activation_delay = cfg.tab_activation_delay
        self._tab_close_delay = cfg.tab_close_delay
        self._video_recording_enabled = cfg.video_recording_enabled

        self._lock = asyncio.Lock()
        self._playwright = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None
        self._tab_switched = False

        self._download_manager = DownloadManager(self._downloads_dir)
        self._tasks: set[asyncio.Task[Any]] = set()

        # Video recording manager (uses CDP screencast)
        self._video_manager = VideoRecordingManager()
        self._video_manager.set_viewport(*self._viewport)

    @property
    def viewport(self) -> tuple[int, int]:
        return self._viewport

    @property
    def video_recording_enabled(self) -> bool:
        return self._video_recording_enabled

    @property
    def is_video_recording(self) -> bool:
        return self._video_manager.is_recording

    @property
    def page(self) -> Page:
        page = self._page
        if not page or page.is_closed():
            raise RuntimeError("Browser has not been started yet.")
        return page

    async def ensure_started(self) -> Page:
        start = time.perf_counter()
        async with self._lock:
            page = self._page
            if page and not page.is_closed():
                LOGGER.debug("Browser already started; reusing existing page (%.2fs)", time.perf_counter() - start)
                return page
            page = await self._start_locked()
            LOGGER.debug("Browser started fresh in %.2fs", time.perf_counter() - start)
            return page

    async def capture_viewport(self) -> ScreenshotCapture:
        restart_note: Optional[str] = None
        try:
            page = await self.ensure_started()
            if page.is_closed():
                raise RuntimeError("Page already closed")
            data = await page.screenshot(type="png")
        except Exception as exc:
            if "closed" in str(exc).lower():
                LOGGER.warning("Browser was closed during screenshot, restarting...")
                page = await self._restart_after_failure()
                data = await page.screenshot(type="png")
                restart_note = "Browser was restarted due to unexpected closure."
            else:
                raise

        return ScreenshotCapture(data=data, page=page, restart_note=restart_note)

    async def close_current_tab(self) -> dict[str, Any]:
        async with self._lock:
            context = self._context
            current = self._page
            if not context or not current:
                return {"closed": False, "error": "No active browser context"}
            if len(context.pages) <= 1:
                return {"closed": False, "error": "Cannot close the last tab"}

            await current.close()

        await asyncio.sleep(self._tab_close_delay)

        async with self._lock:
            context = self._context
            if not context:
                self._page = None
                return {"closed": True, "message": "Tab closed"}

            remaining = [p for p in context.pages if not p.is_closed()]
            if not remaining:
                self._page = None
                return {"closed": True, "message": "Tab closed"}

            next_page = remaining[-1]
            self._page = next_page
            self._tab_switched = True
            self._register_download_listener(next_page)

        await next_page.bring_to_front()
        return {"closed": True, "message": "Tab closed, switched to previous tab"}

    def check_and_clear_tab_switch(self) -> bool:
        if self._tab_switched:
            self._tab_switched = False
            return True
        return False

    async def close(self) -> None:
        async with self._lock:
            context = self._context
            playwright = self._playwright
            self._context = None
            self._playwright = None
            self._page = None
            self._tab_switched = False
            tasks = list(self._tasks)
            self._tasks.clear()

        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

        if context:
            await context.close()
        if playwright:
            await playwright.stop()

    async def _start_locked(self) -> Page:
        start = time.perf_counter()
        self._user_data_dir.mkdir(parents=True, exist_ok=True)
        self._downloads_dir.mkdir(parents=True, exist_ok=True)

        LOGGER.debug("Starting Playwright and launching persistent context (profile=%s, downloads=%s)", self._user_data_dir, self._downloads_dir)
        self._playwright = await async_playwright().start()
        LOGGER.debug("Playwright started in %.2fs", time.perf_counter() - start)

        launch_start = time.perf_counter()
        context = await self._playwright.chromium.launch_persistent_context(
            user_data_dir=str(self._user_data_dir),
            headless=False,
            channel="chrome",  # Use system Chrome for codec support (H.264/AAC)
            viewport={"width": self._viewport[0], "height": self._viewport[1]},
            ignore_https_errors=True,
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            accept_downloads=True,
            downloads_path=str(self._downloads_dir),
            args=[
                "--disable-blink-features=AutomationControlled",
                "--safebrowsing-disable-download-protection",
                "--safebrowsing-disable-extension-blacklist",
                "--disable-popup-blocking",
            ],
            ignore_default_args=["--disable-extensions"],
            chromium_sandbox=False,
        )
        LOGGER.debug("Persistent context launched in %.2fs", time.perf_counter() - launch_start)
        self._context = context
        context.on("page", self._handle_new_page)
        context.on("download", self._handle_download_event)  # type: ignore[arg-type]

        # Some detectors expect navigator.webdriver to exist but be false and also check
        # reflection APIs for the property. Patch the context once so they see a "real" browser.
        await context.add_init_script(
            """
            if (window.__geminiWebdriverEvaded) {
                return;
            }
            window.__geminiWebdriverEvaded = true;

            const navigatorProto = Object.getPrototypeOf(navigator);
            if (navigator.hasOwnProperty('webdriver')) {
                delete navigator.webdriver;
            }
            if ('webdriver' in navigatorProto) {
                delete navigatorProto.webdriver;
            }
            Object.defineProperty(navigatorProto, 'webdriver', {
                get: () => false,
                configurable: true,
                enumerable: false
            });

            const isNavigatorOrProto = (obj) => obj === navigator || obj === navigatorProto;
            const filter = (keys) =>
                Array.isArray(keys) ? keys.filter((key) => key !== 'webdriver') : keys;

            const patchDescriptor = (target) =>
                new Proxy(target, {
                    apply(original, thisArg, args) {
                        const value = Reflect.apply(original, thisArg, args);
                        const obj = args[0];
                        if (isNavigatorOrProto(obj)) {
                            if (Array.isArray(value)) {
                                return filter(value);
                            }
                            if (value && typeof value === 'object' && 'webdriver' in value) {
                                const { webdriver, ...rest } = value;
                                return rest;
                            }
                        }
                        return value;
                    }
                });

            Object.getOwnPropertyNames = patchDescriptor(Object.getOwnPropertyNames);
            Object.getOwnPropertySymbols = patchDescriptor(Object.getOwnPropertySymbols);
            Reflect.ownKeys = patchDescriptor(Reflect.ownKeys);
            Object.getOwnPropertyDescriptors = patchDescriptor(Object.getOwnPropertyDescriptors);
            Object.keys = new Proxy(Object.keys, {
                apply(original, thisArg, args) {
                    const result = Reflect.apply(original, thisArg, args);
                    if (isNavigatorOrProto(args[0])) {
                        return filter(result);
                    }
                    return result;
                }
            });

            Object.getOwnPropertyDescriptor = new Proxy(Object.getOwnPropertyDescriptor, {
                apply(original, thisArg, args) {
                    const [obj, prop] = args;
                    if (prop === 'webdriver' && isNavigatorOrProto(obj)) {
                        return undefined;
                    }
                    return Reflect.apply(original, thisArg, args);
                }
            });
            """
        )

        page_start = time.perf_counter()
        page = context.pages[0] if context.pages else await context.new_page()
        self._page = page
        self._tab_switched = False
        self._register_download_listener(page)

        if page.url in {"", "about:blank"}:
            await page.goto("about:blank")

        # Short pause keeps Chromium from missing the first screenshot when the profile is cold.
        await asyncio.sleep(self._startup_delay)
        LOGGER.debug(
            "Page ready in %.2fs (including %.2fs startup sleep); total start %.2fs",
            time.perf_counter() - page_start,
            self._startup_delay,
            time.perf_counter() - start,
        )
        await page.bring_to_front()
        return page

    async def _restart_after_failure(self) -> Page:
        await self.close()
        return await self.ensure_started()

    def _handle_new_page(self, page: Page) -> None:
        self._register_download_listener(page)
        self._track_task(self._adopt_new_page(page))

    async def _adopt_new_page(self, page: Page) -> None:
        await asyncio.sleep(self._tab_activation_delay)
        async with self._lock:
            if not self._context:
                return
            previous = self._page
            self._page = page
            self._tab_switched = True
            self._register_download_listener(page)

            if previous and previous is not page and previous.url == "about:blank":
                try:
                    await previous.close()
                except Exception:
                    LOGGER.debug(
                        "Unable to close placeholder about:blank page during tab switch"
                    )

        await page.bring_to_front()

    def _handle_download_event(self, download: Download) -> None:
        self._track_task(self._download_manager.process(download))

    def _register_download_listener(self, page: Page) -> None:
        if getattr(page, "_gemini_download_listener", False):
            return
        page.on("download", self._handle_download_event)  # type: ignore[arg-type]
        setattr(page, "_gemini_download_listener", True)

    def _track_task(self, coro: Coroutine[Any, Any, Any]) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._on_task_done)

    def _on_task_done(self, task: asyncio.Task[Any]) -> None:
        self._tasks.discard(task)
        if task.cancelled():
            return
        try:
            exc = task.exception()
        except asyncio.CancelledError:  # pragma: no cover - defensive
            return
        if exc:
            LOGGER.error("Background task failed: %s", exc)

    # -------------------------------------------------------------------------
    # Video Recording (delegated to VideoRecordingManager)
    # -------------------------------------------------------------------------

    async def start_video_recording(self) -> None:
        """Start recording video of browser actions using CDP screencast."""
        page = self._page
        if page and not page.is_closed():
            await self._video_manager.start(page)

    async def stop_video_recording(self, *, last_seconds: Optional[int] = None) -> Optional[VideoCapture]:
        """Stop video recording and return the captured video."""
        return await self._video_manager.stop(last_seconds=last_seconds)
