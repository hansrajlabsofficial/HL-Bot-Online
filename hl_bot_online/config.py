"""Configuration and bot workspace persistence for HL Bot Online."""

from __future__ import annotations

import json
import os
import re
import sys
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from hl_bot_online import APP_NAME


def get_app_data_dir() -> Path:
    """Return the persistent application data directory."""
    override = os.environ.get("HL_BOT_ONLINE_DATA_DIR")
    if override:
        path = Path(override)
    elif sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if local_app_data:
            path = Path(local_app_data) / APP_NAME
        else:
            path = Path.home() / "AppData" / "Local" / APP_NAME
    else:
        path = Path.home() / ".local" / "share" / "hl-bot-online"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_bots_root_dir() -> Path:
    """Return the root directory where managed bots and their venvs live."""
    bots_dir = get_app_data_dir() / "bots"
    bots_dir.mkdir(parents=True, exist_ok=True)
    return bots_dir


def get_logs_dir() -> Path:
    """Return the directory for application logs."""
    logs_dir = get_app_data_dir() / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    return logs_dir


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def slugify_bot_name(name: str) -> str:
    """Create a filesystem-safe folder slug for a bot name."""
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip()).strip("-_").lower()
    return cleaned or "discord-bot"


@dataclass
class AppSettings:
    """Global application settings."""

    launch_on_startup: bool = False
    minimize_to_tray: bool = True
    start_minimized: bool = False
    check_updates_on_startup: bool = True
    auto_start_bots: bool = True
    active_bot_id: Optional[str] = None
    last_update_check: Optional[str] = None
    skipped_version: Optional[str] = None
    background_theme: str = "obsidian"
    custom_background_path: str = ""
    enable_animations: bool = True
    first_launch_discord_opened: bool = False
    streamer_mode: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AppSettings":
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}  # type: ignore[attr-defined]
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)


@dataclass
class BotProfile:
    """Metadata and configuration for a managed Discord bot."""

    id: str
    name: str
    source_type: str  # "github" | "local"
    source_location: str  # GitHub URL or original local path
    workspace_dir: str  # Directory containing the bot source files
    venv_dir: str  # Directory containing the bot Python virtualenv
    entrypoint: str = ""  # Relative path to main script (e.g. "bot.py")
    runtime: str = "python"  # "python" | "node"
    branch: str = ""
    auto_restart: bool = True
    auto_start: bool = False
    dependencies_installed: bool = False
    detected_packages: List[str] = field(default_factory=list)
    env_vars: Dict[str, str] = field(default_factory=dict)
    created_at: str = field(default_factory=_utc_now_iso)
    updated_at: str = field(default_factory=_utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BotProfile":
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}  # type: ignore[attr-defined]
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)


class ConfigStore:
    """Reads and writes AppSettings and BotProfile entries safely."""

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self.data_dir = Path(data_dir) if data_dir else get_app_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.settings_file = self.data_dir / "settings.json"
        self.bots_file = self.data_dir / "bots.json"

    def load_settings(self) -> AppSettings:
        if not self.settings_file.exists():
            return AppSettings()
        try:
            raw = json.loads(self.settings_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return AppSettings.from_dict(raw)
        except (OSError, json.JSONDecodeError):
            pass
        return AppSettings()

    def save_settings(self, settings: AppSettings) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.settings_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(settings.to_dict(), indent=2), encoding="utf-8")
        tmp.replace(self.settings_file)

    def load_bots(self) -> List[BotProfile]:
        if not self.bots_file.exists():
            return []
        try:
            raw = json.loads(self.bots_file.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                return [BotProfile.from_dict(item) for item in raw if isinstance(item, dict)]
        except (OSError, json.JSONDecodeError):
            pass
        return []

    def save_bots(self, bots: List[BotProfile]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.bots_file.with_suffix(".tmp")
        payload = [bot.to_dict() for bot in bots]
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self.bots_file)

    def get_bot(self, bot_id: str) -> Optional[BotProfile]:
        for bot in self.load_bots():
            if bot.id == bot_id:
                return bot
        return None

    def upsert_bot(self, profile: BotProfile) -> BotProfile:
        profile.updated_at = _utc_now_iso()
        bots = self.load_bots()
        for idx, existing in enumerate(bots):
            if existing.id == profile.id:
                bots[idx] = profile
                self.save_bots(bots)
                return profile
        bots.append(profile)
        self.save_bots(bots)
        return profile

    def remove_bot(self, bot_id: str) -> bool:
        bots = self.load_bots()
        filtered = [b for b in bots if b.id != bot_id]
        if len(filtered) == len(bots):
            return False
        self.save_bots(filtered)
        return True

    def allocate_bot_dirs(self, bot_name: str) -> tuple[str, Path, Path]:
        """Generate a unique bot ID and workspace/venv directories."""
        bot_id = f"{slugify_bot_name(bot_name)}-{uuid.uuid4().hex[:6]}"
        base_dir = self.data_dir / "bots" / bot_id
        workspace_dir = base_dir / "source"
        venv_dir = base_dir / ".venv"
        workspace_dir.mkdir(parents=True, exist_ok=True)
        return bot_id, workspace_dir, venv_dir
