"""Fast screen capture and image preparation for local vision models."""

from __future__ import annotations

import base64
import io
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

from PIL import Image


class ScreenCaptureError(RuntimeError):
    """Raised when screen capture fails."""


def encode_image_for_vlm(
    image: Image.Image,
    max_width: int = 1280,
    jpeg_quality: int = 80,
) -> str:
    """Resize an image preserving aspect ratio and encode as base64 JPEG."""
    rgb = image.convert("RGB")
    if max_width > 0 and rgb.width > max_width:
        ratio = max_width / float(rgb.width)
        new_height = max(1, int(rgb.height * ratio))
        rgb = rgb.resize((max_width, new_height), Image.Resampling.LANCZOS)

    buffer = io.BytesIO()
    rgb.save(buffer, format="JPEG", quality=jpeg_quality, optimize=True)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def capture_screen_base64(
    max_width: int = 1280,
    monitor_index: int = 1,
    save_dir: Optional[Path] = None,
) -> Tuple[str, Optional[Path]]:
    """Capture the primary monitor (or virtual screen) and return (base64_jpeg, saved_path)."""
    try:
        import mss
    except ImportError as exc:
        raise ScreenCaptureError("mss is required for screen capture.") from exc

    try:
        with mss.mss() as sct:
            monitors = sct.monitors
            idx = monitor_index if monitor_index < len(monitors) else 0
            shot = sct.grab(monitors[idx])
            image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    except Exception as exc:
        raise ScreenCaptureError(f"Failed to capture screen: {exc}") from exc

    saved_path: Optional[Path] = None
    if save_dir is not None:
        save_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        saved_path = save_dir / f"capture_{stamp}.jpg"
        image.save(saved_path, format="JPEG", quality=75)

    return encode_image_for_vlm(image, max_width=max_width), saved_path


def compute_b64_fingerprint(image_base64: str) -> Optional[bytes]:
    """Compute a tiny 32x18 grayscale fingerprint (576 bytes) from a base64 image."""
    try:
        raw = base64.b64decode(image_base64)
        with Image.open(io.BytesIO(raw)) as img:
            thumb = img.convert("L").resize((32, 18), Image.Resampling.BILINEAR)
            return thumb.tobytes()
    except Exception:
        return None


def fingerprints_similar(
    fp_a: Optional[bytes],
    fp_b: Optional[bytes],
    max_mean_diff: float = 3.0,
) -> bool:
    """Return True if two screen fingerprints are visually almost identical."""
    if not fp_a or not fp_b or len(fp_a) != len(fp_b):
        return False
    total_diff = sum(abs(a - b) for a, b in zip(fp_a, fp_b))
    mean_diff = total_diff / len(fp_a)
    return mean_diff <= max_mean_diff

