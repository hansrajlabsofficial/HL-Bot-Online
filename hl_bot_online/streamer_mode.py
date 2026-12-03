"""Streamer Mode utilities: exclude app windows from live streams/capture and redact secrets."""

from __future__ import annotations

import re
import sys
import tkinter as tk
from typing import Iterable, Optional

WDA_NONE = 0x00000000
WDA_MONITOR = 0x00000001
WDA_EXCLUDEFROMCAPTURE = 0x00000011
GA_ROOT = 2

_DISCORD_TOKEN_RE = re.compile(r"\b[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{20,}\b")
_DISCORD_WEBHOOK_RE = re.compile(
    r"https?://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/webhooks/[^\s\"'<>]+"
)
_WINDOWS_USER_PATH_RE = re.compile(r"([A-Za-z]:\\Users\\)([^\\/\s\"']+)", re.IGNORECASE)
_LOCAL_ABS_PATH_RE = re.compile(r"\b[A-Za-z]:\\(?:[^\\/:*?\"<>|\r\n]+\\)*[^\\/:*?\"<>|\r\n]*")


def set_window_capture_protection(window: tk.Misc, enabled: bool) -> bool:
    """Exclude (or restore) a Tkinter top-level window from screen capture / Discord stream."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        window.update_idletasks()
        user32 = ctypes.windll.user32
        hwnd = user32.GetAncestor(window.winfo_id(), GA_ROOT)
        if not hwnd:
            hwnd = user32.GetParent(window.winfo_id()) or window.winfo_id()
        if not hwnd:
            return False

        if enabled:
            res = user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
            if not res:
                res = user32.SetWindowDisplayAffinity(hwnd, WDA_MONITOR)
            return bool(res)
        return bool(user32.SetWindowDisplayAffinity(hwnd, WDA_NONE))
    except Exception:  # noqa: BLE001
        return False


def apply_streamer_mode_to_app_windows(root: tk.Tk, enabled: bool) -> bool:
    """Apply capture protection to the main window and any open Toplevel dialogs."""
    ok = set_window_capture_protection(root, enabled)
    for child in root.winfo_children():
        if isinstance(child, tk.Toplevel) and child.winfo_exists():
            set_window_capture_protection(child, enabled)
    return ok


def mask_local_path(path_str: str, streamer_mode: bool) -> str:
    """Mask local filesystem paths with '***' when Streamer Mode is enabled."""
    if not streamer_mode or not path_str:
        return path_str
    text = path_str.strip()
    if text.lower().startswith(("http://", "https://")):
        return _DISCORD_WEBHOOK_RE.sub("***", text)
    return "***"


def redact_sensitive_text(
    text: str,
    streamer_mode: bool,
    extra_secrets: Optional[Iterable[str]] = None,
) -> str:
    """Mask tokens, webhook URLs, .env secrets, and local paths with '***' in Streamer Mode."""
    if not streamer_mode or not text:
        return text
    cleaned = _DISCORD_TOKEN_RE.sub("***", text)
    cleaned = _DISCORD_WEBHOOK_RE.sub("***", cleaned)
    cleaned = _WINDOWS_USER_PATH_RE.sub(r"\1***", cleaned)
    cleaned = _LOCAL_ABS_PATH_RE.sub("***", cleaned)
    if extra_secrets:
        for secret in extra_secrets:
            val = (secret or "").strip()
            if len(val) >= 4 and val in cleaned:
                cleaned = cleaned.replace(val, "***")
    return cleaned
