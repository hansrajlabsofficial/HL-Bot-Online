"""Interactive shell command runner scoped to a bot's workspace and virtual environment."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable, Dict, Optional

from hl_bot_online.config import BotProfile
from hl_bot_online.settings_detector import parse_env_file

ShellOutputCallback = Callable[[str, str], None]  # (bot_id, line)
ShellDoneCallback = Callable[[str, int], None]  # (bot_id, return_code)


def _subprocess_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


class BotShellRunner:
    """Executes user-typed shell commands inside a bot's workspace and .venv."""

    def __init__(
        self,
        on_output: Optional[ShellOutputCallback] = None,
        on_done: Optional[ShellDoneCallback] = None,
    ) -> None:
        self._on_output = on_output
        self._on_done = on_done
        self._lock = threading.RLock()
        self._active_procs: Dict[str, subprocess.Popen[str]] = {}

    def is_busy(self, bot_id: str) -> bool:
        with self._lock:
            proc = self._active_procs.get(bot_id)
            return proc is not None and proc.poll() is None

    def build_shell_env(self, profile: BotProfile) -> Dict[str, str]:
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        venv_dir = Path(profile.venv_dir)
        scripts_dir = venv_dir / ("Scripts" if sys.platform == "win32" else "bin")
        if scripts_dir.exists():
            env["VIRTUAL_ENV"] = str(venv_dir)
            env["PATH"] = f"{scripts_dir}{os.pathsep}{env.get('PATH', '')}"

        env_file = Path(profile.workspace_dir) / ".env"
        if env_file.exists():
            for k, v in parse_env_file(env_file).items():
                if v:
                    env[k] = v

        for k, v in profile.env_vars.items():
            if k.strip():
                env[k.strip()] = v

        return env

    def run_command(self, profile: BotProfile, command: str) -> None:
        """Run a shell command asynchronously inside the bot's workspace."""
        cmd_text = command.strip()
        if not cmd_text:
            return
        bot_id = profile.id
        if self.is_busy(bot_id):
            if self._on_output:
                self._on_output(bot_id, "[Shell] A command is already running. Stop it first.")
            return

        workspace = Path(profile.workspace_dir)
        workspace.mkdir(parents=True, exist_ok=True)
        env = self.build_shell_env(profile)

        if self._on_output:
            self._on_output(bot_id, f"$ {cmd_text}")

        use_shell = False
        if sys.platform == "win32":
            # Support common Unix-like shortcuts like `ll` cleanly in PowerShell
            if cmd_text == "ll":
                exec_target: str | list[str] = ["powershell", "-NoProfile", "-Command", "Get-ChildItem -Force"]
            elif cmd_text.startswith("ls ") or cmd_text == "ls":
                exec_target = ["powershell", "-NoProfile", "-Command", cmd_text]
            else:
                exec_target = cmd_text
                use_shell = True
        else:
            exec_target = cmd_text
            use_shell = True

        proc = subprocess.Popen(
            exec_target,
            cwd=str(workspace),
            env=env,
            shell=use_shell,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=_subprocess_flags(),
        )

        with self._lock:
            self._active_procs[bot_id] = proc

        def _reader() -> None:
            try:
                if proc.stdout is not None:
                    for raw in proc.stdout:
                        line = raw.rstrip("\r\n")
                        if line and self._on_output:
                            self._on_output(bot_id, line)
            finally:
                if proc.stdout is not None:
                    try:
                        proc.stdout.close()
                    except OSError:
                        pass
                rc = proc.wait()
                with self._lock:
                    if self._active_procs.get(bot_id) is proc:
                        self._active_procs.pop(bot_id, None)
                if self._on_done:
                    self._on_done(bot_id, rc)

        threading.Thread(target=_reader, daemon=True, name=f"Shell-{bot_id}").start()

    def stop_command(self, bot_id: str) -> None:
        with self._lock:
            proc = self._active_procs.get(bot_id)
        if proc is None or proc.poll() is not None:
            return
        try:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=_subprocess_flags(),
                )
            else:
                proc.terminate()
        except Exception:  # noqa: BLE001
            pass

    def stop_all(self) -> None:
        with self._lock:
            ids = list(self._active_procs.keys())
        for bid in ids:
            self.stop_command(bid)
