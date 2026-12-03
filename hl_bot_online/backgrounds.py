"""Background wallpaper management: built-in presets, local upload, and URL download."""

from __future__ import annotations

import hashlib
import io
import re
import shutil
import urllib.parse
import urllib.request
from pathlib import Path
from typing import List, Optional, Tuple

from hl_bot_online.config import get_app_data_dir
from hl_bot_online.tray import get_bundled_asset_path

BUILTIN_PREFIX = "builtin:"
MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024  # 20 MB

BUILTIN_BACKGROUNDS: Tuple[Tuple[str, str], ...] = (
    ("", "None (Animated Particles)"),
    ("builtin:project_exe.jpg", "Project.EXE"),
    ("builtin:neon_focus.jpg", "Neon Focus"),
    ("builtin:sunset_room.jpg", "Sunset Lounge"),
    ("builtin:assembly_cyber.jpg", "Assembly Cyber"),
)

VALID_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}


def get_custom_backgrounds_dir(data_dir: Optional[Path] = None) -> Path:
    """Return directory where uploaded and downloaded user wallpapers are stored."""
    base = Path(data_dir) if data_dir else get_app_data_dir()
    bg_dir = base / "backgrounds"
    bg_dir.mkdir(parents=True, exist_ok=True)
    return bg_dir


def resolve_background_path(spec: str) -> Optional[Path]:
    """Resolve a background spec ('builtin:<file>' or local file path) to an existing Path."""
    text = (spec or "").strip()
    if not text:
        return None
    if text.startswith(BUILTIN_PREFIX):
        rel = text[len(BUILTIN_PREFIX) :].lstrip("/\\")
        if not rel:
            return None
        return get_bundled_asset_path(f"backgrounds/{rel}")
    p = Path(text)
    return p if p.exists() and p.is_file() else None


def _validate_image_bytes(data: bytes) -> str:
    """Verify bytes represent a valid image and return normalized lowercase format extension."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as img:
            img.verify()
            fmt = (img.format or "PNG").lower()
            return ".jpg" if fmt == "jpeg" else f".{fmt}"
    except ImportError:
        # Minimal magic-byte check when Pillow is unavailable
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            return ".png"
        if data.startswith(b"\xff\xd8\xff"):
            return ".jpg"
        if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
            return ".webp"
        if data.startswith((b"GIF87a", b"GIF89a")):
            return ".gif"
        if data.startswith(b"BM"):
            return ".bmp"
        raise ValueError("Selected file is not a supported image format.")
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Invalid or unsupported image: {exc}") from exc


def upload_background_file(src_path: Path, data_dir: Optional[Path] = None) -> Path:
    """Validate and copy a local image file into persistent app backgrounds directory."""
    src = Path(src_path)
    if not src.exists() or not src.is_file():
        raise FileNotFoundError(f"Background image not found: {src}")

    raw = src.read_bytes()
    if not raw:
        raise ValueError("Selected image file is empty.")
    ext = _validate_image_bytes(raw)

    stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", src.stem).strip("_") or "wallpaper"
    short_hash = hashlib.sha1(raw).hexdigest()[:8]
    target_dir = get_custom_backgrounds_dir(data_dir)
    dest = target_dir / f"{stem}_{short_hash}{ext}"
    if not dest.exists():
        shutil.copy2(src, dest)
    return dest


def download_background_url(
    url: str,
    data_dir: Optional[Path] = None,
    timeout: int = 20,
) -> Path:
    """Download an image from an HTTP(S) URL, verify it, and store it locally."""
    clean_url = url.strip()
    if not clean_url:
        raise ValueError("Background URL cannot be empty.")

    parsed = urllib.parse.urlparse(clean_url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("Please enter a valid http:// or https:// image URL.")

    req = urllib.request.Request(
        clean_url,
        headers={
            "User-Agent": "HL-Bot-Online/1.0",
            "Accept": "image/*,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        chunks: List[bytes] = []
        total = 0
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_DOWNLOAD_BYTES:
                raise ValueError("Image exceeds the 20 MB maximum size limit.")
            chunks.append(chunk)
        raw = b"".join(chunks)

    if not raw:
        raise ValueError("Downloaded response was empty.")

    ext = _validate_image_bytes(raw)
    url_name = Path(urllib.parse.unquote(parsed.path)).stem
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", url_name).strip("_") or "web_bg"
    short_hash = hashlib.sha1(clean_url.encode("utf-8")).hexdigest()[:8]
    dest = get_custom_backgrounds_dir(data_dir) / f"{stem[:32]}_{short_hash}{ext}"
    dest.write_bytes(raw)
    return dest


def list_saved_custom_backgrounds(data_dir: Optional[Path] = None) -> List[Path]:
    """Return user-uploaded/downloaded backgrounds sorted newest first."""
    bg_dir = get_custom_backgrounds_dir(data_dir)
    files = [
        p
        for p in bg_dir.iterdir()
        if p.is_file() and p.suffix.lower() in VALID_IMAGE_EXTENSIONS
    ]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return files
