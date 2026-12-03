"""Automatic entrypoint and settings/environment variable detection."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache"}

PREFERRED_ENTRYPOINTS = [
    "bot.py",
    "main.py",
    "run.py",
    "app.py",
    "start.py",
    "index.py",
    "src/bot.py",
    "src/main.py",
    "src/run.py",
    "bot/main.py",
]

BOT_CODE_SIGNALS = (
    "discord.Client",
    "commands.Bot",
    "discord.Bot",
    "AutoShardedBot",
    "interactions.Client",
    ".run(",
    '__name__ == "__main__"',
    "__name__ == '__main__'",
)

ENV_VAR_PATTERNS = [
    re.compile(r"""os\.getenv\(\s*["']([A-Z0-9_]+)["'](?:\s*,\s*["']([^"']*)["'])?"""),
    re.compile(r"""os\.environ\.get\(\s*["']([A-Z0-9_]+)["'](?:\s*,\s*["']([^"']*)["'])?"""),
    re.compile(r"""os\.environ\[\s*["']([A-Z0-9_]+)["']\s*\]"""),
]


def detect_entrypoints(project_dir: Path) -> Tuple[str, List[str]]:
    """Return (best_entrypoint, all_candidates) relative to project_dir."""
    if not project_dir.exists():
        return "", []

    # Check Node.js package.json if no python files exist
    py_files: List[Path] = []
    for root, dirs, files in os.walk(project_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fname in files:
            if fname.endswith(".py"):
                py_files.append(Path(root) / fname)

    if py_files:
        scored: List[Tuple[int, str]] = []
        for path in py_files:
            rel = path.relative_to(project_dir).as_posix()
            score = 0
            if rel in PREFERRED_ENTRYPOINTS:
                score += 100 - PREFERRED_ENTRYPOINTS.index(rel) * 5
            elif path.parent == project_dir:
                score += 20
            try:
                content = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                content = ""
            for sig in BOT_CODE_SIGNALS:
                if sig in content:
                    score += 15
            scored.append((score, rel))

        scored.sort(key=lambda item: (-item[0], len(item[1]), item[1]))
        candidates = [rel for _, rel in scored]
        return candidates[0], candidates

    pkg_json = project_dir / "package.json"
    if pkg_json.exists():
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8"))
            main_entry = data.get("main")
            if isinstance(main_entry, str) and (project_dir / main_entry).exists():
                return main_entry, [main_entry]
        except (OSError, json.JSONDecodeError):
            pass
        for js_name in ("index.js", "bot.js", "main.js", "src/index.js"):
            if (project_dir / js_name).exists():
                return js_name, [js_name]

    return "", []


def parse_env_file(env_path: Path) -> Dict[str, str]:
    """Parse a .env file into an ordered dictionary."""
    result: Dict[str, str] = {}
    if not env_path.exists():
        return result
    for raw_line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if (len(val) >= 2) and ((val[0] == val[-1] == '"') or (val[0] == val[-1] == "'")):
            val = val[1:-1]
        if key:
            result[key] = val
    return result


def write_env_file(env_path: Path, env_vars: Dict[str, str]) -> None:
    """Write env_vars cleanly to a .env file."""
    lines: List[str] = ["# Managed by HL Bot Online"]
    for key, val in env_vars.items():
        clean_key = key.strip()
        if not clean_key:
            continue
        if any(ch in val for ch in (" ", "#", '"', "'", "\n")):
            escaped = val.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'{clean_key}="{escaped}"')
        else:
            lines.append(f"{clean_key}={val}")
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def detect_bot_settings(project_dir: Path, existing_env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Discover configuration keys from .env, .env.example, config.json, and source files."""
    merged: Dict[str, str] = {}

    # 1. Seed from template env files first
    for template_name in (".env.example", ".env.sample", ".env.template", "example.env"):
        template_path = project_dir / template_name
        if template_path.exists():
            for k, v in parse_env_file(template_path).items():
                merged.setdefault(k, v)

    # 2. Scan Python source files for os.getenv / os.environ usage
    if project_dir.exists():
        for root, dirs, files in os.walk(project_dir):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for fname in files:
                if not fname.endswith(".py"):
                    continue
                try:
                    content = (Path(root) / fname).read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                for pattern in ENV_VAR_PATTERNS:
                    for match in pattern.finditer(content):
                        key = match.group(1)
                        default_val = match.group(2) if match.lastindex and match.lastindex >= 2 and match.group(2) is not None else ""
                        merged.setdefault(key, default_val)

    # 3. Check config.json if present for common keys
    cfg_json = project_dir / "config.json"
    if cfg_json.exists():
        try:
            data = json.loads(cfg_json.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for key in ("token", "TOKEN", "DISCORD_TOKEN", "prefix", "PREFIX"):
                    if key in data and isinstance(data[key], (str, int, float)):
                        upper_key = "DISCORD_TOKEN" if key.lower() == "token" else key.upper()
                        merged.setdefault(upper_key, str(data[key]))
        except (OSError, json.JSONDecodeError):
            pass

    # 4. Overlay actual .env file values
    actual_env = project_dir / ".env"
    if actual_env.exists():
        for k, v in parse_env_file(actual_env).items():
            merged[k] = v

    # 5. Overlay saved profile env vars (non-empty takes precedence, keys preserved)
    if existing_env:
        for k, v in existing_env.items():
            if v or k not in merged:
                merged[k] = v

    # Ensure a token field is always easy to configure
    has_token_key = any("TOKEN" in k.upper() for k in merged)
    if not has_token_key:
        merged["DISCORD_TOKEN"] = ""

    return merged


def apply_bot_settings(project_dir: Path, env_vars: Dict[str, str]) -> None:
    """Persist env_vars to .env and mirror token/prefix into config.json if present."""
    write_env_file(project_dir / ".env", env_vars)

    cfg_json = project_dir / "config.json"
    if cfg_json.exists():
        try:
            data = json.loads(cfg_json.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                updated = False
                token_val = env_vars.get("DISCORD_TOKEN") or env_vars.get("BOT_TOKEN") or env_vars.get("TOKEN")
                if token_val:
                    for tk in ("token", "TOKEN", "DISCORD_TOKEN"):
                        if tk in data:
                            data[tk] = token_val
                            updated = True
                prefix_val = env_vars.get("PREFIX") or env_vars.get("COMMAND_PREFIX")
                if prefix_val:
                    for pk in ("prefix", "PREFIX", "command_prefix"):
                        if pk in data:
                            data[pk] = prefix_val
                            updated = True
                if updated:
                    cfg_json.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except (OSError, json.JSONDecodeError):
            pass
