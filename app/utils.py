import base64
from typing import Tuple


def encode_png(data: bytes) -> str:
    """Return a data URL representing PNG bytes."""
    return "data:image/png;base64," + base64.b64encode(data).decode("utf-8")


def encode_video(data: bytes, mime_type: str = "video/webm") -> str:
    """Return a data URL representing video bytes."""
    return f"data:{mime_type};base64," + base64.b64encode(data).decode("utf-8")


def denormalize_coordinate(coord: float, maximum: int) -> int:
    """Pass through pixel coordinate (no conversion needed).

    Note: Previously converted 0-1000 scale to pixels. Now coordinates
    are already in pixels, so this just clamps to valid range.
    """
    return max(0, min(int(coord), maximum))


def denormalize_point(x: float, y: float, viewport: Tuple[int, int]) -> Tuple[int, int]:
    """Pass through pixel coordinates (clamped to viewport).

    Note: Previously converted 0-1000 scale to pixels. Now coordinates
    are already in pixels, so this just validates the range.
    """
    width, height = viewport
    return (
        denormalize_coordinate(x, width),
        denormalize_coordinate(y, height),
    )
