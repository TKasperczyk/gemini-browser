"""Video recording manager using CDP screencast."""

from __future__ import annotations

import asyncio
import base64
import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from .config import MAX_VIDEO_FRAMES, VIDEO_ENCODING_TARGET_FRAMES

if TYPE_CHECKING:
    from playwright.async_api import Page

LOGGER = logging.getLogger(__name__)


@dataclass
class VideoCapture:
    """Captured video data."""

    data: bytes
    mime_type: str


ENCODE_FPS = 24  # fps used when encoding frames
SCREENCAST_QUALITY = 80  # JPEG quality for CDP screencast (0-100)
NVENC_BITRATE = "2M"  # H.264 NVENC target bitrate
VP8_BITRATE = "1M"  # VP8 CPU encoding target bitrate
VP8_CPU_USED = "5"  # VP8 cpu-used setting (0-16, higher = faster/lower quality)


class VideoRecordingManager:
    """Manages video recording using CDP screencast.

    This class encapsulates all video recording functionality including:
    - Starting/stopping CDP screencast
    - Frame buffering with memory limits
    - Video encoding with ffmpeg (GPU/CPU fallback)
    """

    def __init__(self, max_frames: int = MAX_VIDEO_FRAMES) -> None:
        self._max_frames = max_frames
        self._recording = False
        self._frames: list[bytes] = []
        self._pending_acks: list[asyncio.Task[None]] = []
        self._cdp_session = None
        self._last_mime = "video/webm"
        self._viewport: tuple[int, int] = (1440, 900)

    def set_viewport(self, width: int, height: int) -> None:
        """Set the viewport size for recording."""
        self._viewport = (width, height)

    @property
    def is_recording(self) -> bool:
        return self._recording

    async def start(self, page: Page) -> None:
        """Start recording video of browser actions using CDP screencast."""
        if self._recording:
            LOGGER.warning("Video recording already in progress")
            return

        if not page or page.is_closed():
            LOGGER.warning("Cannot start video recording: no active page")
            return

        self._frames.clear()
        self._pending_acks.clear()
        self._recording = True

        try:
            cdp = await page.context.new_cdp_session(page)
            self._cdp_session = cdp

            # Handle incoming frames with a soft cap to avoid unbounded memory use
            def on_frame(params: dict) -> None:
                if not self._recording:
                    return

                frame_data = base64.b64decode(params["data"])
                if len(self._frames) < self._max_frames:
                    self._frames.append(frame_data)
                else:
                    # Still ack frames to keep the screencast alive, but drop data beyond the cap
                    if len(self._frames) == self._max_frames:
                        LOGGER.warning(
                            "Video frame buffer reached cap (%d frames); dropping additional frames",
                            self._max_frames,
                        )
                        # Append a sentinel so we only log once per recording session
                        self._frames.append(b"")

                # Periodically clean up completed ack tasks to prevent memory growth
                # Keep only tasks that are still pending
                self._pending_acks = [t for t in self._pending_acks if not t.done()]

                # Acknowledge frame to continue receiving - track task for cleanup
                ack_task = asyncio.create_task(
                    cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})
                )
                self._pending_acks.append(ack_task)

            cdp.on("Page.screencastFrame", on_frame)

            # Start screencast - capture at viewport size, JPEG format for smaller size
            await cdp.send(
                "Page.startScreencast",
                {
                    "format": "jpeg",
                    "quality": SCREENCAST_QUALITY,
                    "maxWidth": self._viewport[0],
                    "maxHeight": self._viewport[1],
                    "everyNthFrame": 1,  # Every frame
                },
            )
            LOGGER.debug("Video recording started")
        except Exception as exc:
            LOGGER.warning("Failed to start video recording: %s", exc)
            self._recording = False
            self._frames.clear()
            self._pending_acks.clear()
            self._cdp_session = None

    async def stop(self, *, last_seconds: Optional[int] = 60) -> Optional[VideoCapture]:
        """Stop video recording and return the captured video."""
        if not self._recording:
            return None

        self._recording = False
        cdp = self._cdp_session

        try:
            # Wait for pending frame acknowledgments to complete (prevent resource leak)
            if self._pending_acks:
                await asyncio.gather(*self._pending_acks, return_exceptions=True)

            if cdp:
                # Stop screencast first, then always attempt to detach
                try:
                    await cdp.send("Page.stopScreencast")
                except Exception as exc:
                    LOGGER.warning("Error stopping screencast: %s", exc)
                # Always try to detach CDP session to prevent resource leak
                try:
                    await cdp.detach()
                except Exception as exc:
                    LOGGER.warning("Error detaching CDP session: %s", exc)

            frames = [f for f in self._frames if f]  # drop sentinel placeholders

            # Keep only the last N seconds of footage (based on ENCODE_FPS)
            if last_seconds and frames:
                frame_budget = max(1, last_seconds * ENCODE_FPS)
                frames = frames[-frame_budget:]

            if not frames:
                LOGGER.debug("No frames captured during video recording")
                return None

            LOGGER.debug("Captured %d frames, encoding to video", len(frames))

            # Encode frames to video (GPU if available, else CPU)
            try:
                video_bytes = await self._encode_frames(frames)
                if video_bytes:
                    return VideoCapture(data=video_bytes, mime_type=self._last_mime)
            except Exception as exc:
                LOGGER.warning("Failed to encode video: %s", exc)

            return None
        finally:
            # Always clean up resources, even on error
            self._frames.clear()
            self._pending_acks.clear()
            self._cdp_session = None

    async def _encode_frames(self, frames: list[bytes]) -> Optional[bytes]:
        """Encode JPEG frames to video using ffmpeg with GPU acceleration if available."""
        import shutil
        import subprocess

        if not shutil.which("ffmpeg"):
            LOGGER.warning("ffmpeg not found, cannot encode video")
            return None

        # Write frames to temp files inside an isolated temp directory
        # Use a stable temp dir we can inspect after failures/debugging
        tmp_dir_obj = tempfile.TemporaryDirectory(prefix="gemini_video_")
        tmp_dir = Path(tmp_dir_obj.name)
        frame_dir = tmp_dir / "frames"
        frame_dir.mkdir(parents=True, exist_ok=True)

        # Skip frames if we have too many (target ~VIDEO_ENCODING_TARGET_FRAMES = 1 min at 10fps)
        skip = max(1, len(frames) // VIDEO_ENCODING_TARGET_FRAMES)
        if skip > 1:
            LOGGER.debug(
                "Skipping every %d frames to reduce from %d to ~%d (target: %d)",
                skip,
                len(frames),
                len(frames) // skip,
                VIDEO_ENCODING_TARGET_FRAMES,
            )

        frame_idx = 0
        for i, frame_data in enumerate(frames):
            if i % skip != 0:
                continue
            frame_path = frame_dir / f"frame_{frame_idx:05d}.jpg"
            frame_path.write_bytes(frame_data)
            frame_idx += 1

        # Try GPU encoding first (NVENC), fallback to CPU
        outputs_dir = tmp_dir
        encoders = [
            # NVIDIA NVENC (H.264) - fastest
            {
                "name": "nvenc",
                "output": outputs_dir / "output.mp4",
                "mime": "video/mp4",
                "args": ["-c:v", "h264_nvenc", "-preset", "p1", "-b:v", NVENC_BITRATE],
            },
            # CPU VP8 - fallback
            {
                "name": "libvpx",
                "output": outputs_dir / "output.webm",
                "mime": "video/webm",
                "args": [
                    "-c:v",
                    "libvpx",
                    "-b:v",
                    VP8_BITRATE,
                    "-cpu-used",
                    VP8_CPU_USED,
                    "-deadline",
                    "realtime",
                    "-threads",
                    "0",
                ],
            },
        ]

        try:
            for encoder in encoders:
                cmd = [
                    "ffmpeg",
                    "-y",
                    "-framerate",
                    str(ENCODE_FPS),
                    "-i",
                    str(frame_dir / "frame_%05d.jpg"),
                    *encoder["args"],
                    "-an",  # No audio
                    str(encoder["output"]),
                ]

                try:
                    proc = await asyncio.create_subprocess_exec(
                        *cmd,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    await proc.wait()

                    if proc.returncode == 0 and encoder["output"].exists():
                        video_bytes = encoder["output"].read_bytes()
                        LOGGER.debug(
                            "Encoded video with %s: %d bytes (saved at %s)",
                            encoder["name"],
                            len(video_bytes),
                            encoder["output"],
                        )
                        # Update mime type for VideoCapture
                        self._last_mime = encoder["mime"]
                        return video_bytes
                except Exception as exc:
                    LOGGER.debug("Encoder %s failed: %s", encoder["name"], exc)
                    continue

            LOGGER.warning("All video encoders failed; artifacts left at %s for debugging", tmp_dir)
            return None
        finally:
            # Clean up temp directory after successful encoding
            # On failure, the warning above indicates the location for debugging
            try:
                tmp_dir_obj.cleanup()
            except Exception:
                pass  # Cleanup failure is not critical

    async def __aenter__(self) -> "VideoRecordingManager":
        """Context manager entry - does not auto-start."""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit - ensures cleanup."""
        if self._recording:
            await self.stop()
