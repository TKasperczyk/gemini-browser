import base64
import io
from typing import Tuple

from PIL import Image


def encode_png(data: bytes) -> str:
    """Return a data URL representing PNG bytes."""
    return "data:image/png;base64," + base64.b64encode(data).decode("utf-8")


def denormalize_coordinate(coord: float, maximum: int) -> int:
    """Convert a model-provided 0-1000 coordinate back to viewport pixels."""
    return int(float(coord) / 1000 * maximum)


def denormalize_point(x: float, y: float, viewport: Tuple[int, int]) -> Tuple[int, int]:
    width, height = viewport
    return denormalize_coordinate(x, width), denormalize_coordinate(y, height)


def compress_png(data: bytes, max_size_kb: int = 500) -> bytes:
    """Scale a PNG down until it fits under the target size budget."""
    target_bytes = max_size_kb * 1024
    if len(data) <= target_bytes:
        return data

    base_image = Image.open(io.BytesIO(data))
    if base_image.mode not in {"RGB", "RGBA", "P"}:
        base_image = base_image.convert("RGB")

    scale = 1.0
    result = data
    # Gradually shrink the image until it meets the size budget or hits the floor.
    while len(result) > target_bytes and scale > 0.3:
        scale *= 0.85
        new_width = max(1, int(base_image.width * scale))
        new_height = max(1, int(base_image.height * scale))
        resized = base_image.resize((new_width, new_height), Image.Resampling.LANCZOS)

        buffer = io.BytesIO()
        resized.save(buffer, format="PNG", optimize=True)
        result = buffer.getvalue()

    return result
