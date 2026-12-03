"""Subprocess manager for running and monitoring Discord bots."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Optional

from hl_bot_online.config import BotProfile
from hl_bot_online.dependencies import get_venv_python
from hl_bot_online.settings_detector import parse_env_file

LogCallback = Callable[[str, str], None]  # (bot_id, line)
StateCallback = Callable[[str, str], None]  # (bot_id, state)


def _subprocess_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class BotRuntimeStatus:
    """Live runtime state of a managed bot."""

    bot_id: str
    state: str = "stopped"  # stopped | starting | running | restarting | error
    pid: Optional[int] = None
    started_at: Optional[float] = None
    last_exit_code: Optional[int] = None
    restart_count: int = 0


class BotProcessManager:
    """Starts, stops, monitors, and auto-restarts Discord bot processes."""

    def __init__(
        self,
        on_log: Optional[LogCallback] = None,
        on_state_change: Optional[StateCallback] = None,
    ) -> None:
        self._on_log = on_log
        self._on_state_change = on_state_change
        self._lock = threading.RLock()
        self._processes: Dict[str, subprocess.Popen[str]] = {}
        self._statuses: Dict[str, BotRuntimeStatus] = {}
        self._stop_requested: Dict[str, bool] = {}
        self._profiles: Dict[str, BotProfile] = {}

    def _emit_log(self, bot_id: str, line: str) -> None:
        if self._on_log:
            self._on_log(bot_id, line)

    def _set_state(self, bot_id: str, state: str, pid: Optional[int] = None, exit_code: Optional[int] = None) -> None:
        with self._lock:
            status = self._statuses.setdefault(bot_id, BotRuntimeStatus(bot_id=bot_id))
            status.state = state
            if pid is not None or state == "stopped":
                status.pid = pid
            if state == "running" and status.started_at is None:
                status.started_at = time.time()
            elif state in ("stopped", "error"):
                status.started_at = None
            if exit_code is not None:
                status.last_exit_code = exit_code
        if self._on_state_change:
            self._on_state_change(bot_id, state)

    def get_status(self, bot_id: str) -> BotRuntimeStatus:
        with self._lock:
            status = self._statuses.get(bot_id)
            if status is None:
                return BotRuntimeStatus(bot_id=bot_id)
            return BotRuntimeStatus(
                bot_id=status.bot_id,
                state=status.state,
                pid=status.pid,
                started_at=status.started_at,
                last_exit_code=status.last_exit_code,
                restart_count=status.restart_count,
            )

    def is_running(self, bot_id: str) -> bool:
        with self._lock:
            proc = self._processes.get(bot_id)
            return proc is not None and proc.poll() is None

    def running_bot_ids(self) -> list[str]:
        with self._lock:
            return [bid for bid, proc in self._processes.items() if proc.poll() is None]

    def running_pids(self) -> list[int]:
        with self._lock:
            return [proc.pid for proc in self._processes.values() if proc.poll() is None]

    def get_resource_usage(self, bot_id: str) -> Optional[tuple[float, float]]:
        """Return (cpu_percent, memory_mb) if psutil is available and bot is running."""
        with self._lock:
            proc = self._processes.get(bot_id)
            if proc is None or proc.poll() is not None:
                return None
            pid = proc.pid
        try:
            import psutil

            p = psutil.Process(pid)
            mem_mb = p.memory_info().rss / (1024 * 1024)
            for child in p.children(recursive=True):
                try:
                    mem_mb += child.memory_info().rss / (1024 * 1024)
                except psutil.Error:
                    pass
            cpu = p.cpu_percent(interval=0.0)
            return cpu, mem_mb
        except Exception:  # noqa: BLE001
            return None

    def _build_command(self, profile: BotProfile) -> list[str]:
        workspace = Path(profile.workspace_dir)
        entry = workspace / profile.entrypoint
        if not profile.entrypoint or not entry.exists():
            raise FileNotFoundError(
                f"Entrypoint '{profile.entrypoint}' was not found in {workspace}."
            )

        if profile.runtime == "node" or entry.suffix.lower() == ".js":
            node = shutil.which("node")
            if not node:
                raise RuntimeError("Node.js runtime not found on PATH.")
            return [node, str(entry)]

        venv_python = get_venv_python(Path(profile.venv_dir))
        if venv_python.exists():
            python_exe = str(venv_python)
        elif not getattr(sys, "frozen", False):
            python_exe = sys.executable
        else:
            found = shutil.which("python") or shutil.which("python3")
            if not found:
                raise RuntimeError("No Python interpreter available to launch the bot.")
            python_exe = found

        return [python_exe, "-u", str(entry)]

    def _build_env(self, profile: BotProfile) -> Dict[str, str]:
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        # Expose bundled imageio-ffmpeg binary on PATH if system ffmpeg is missing
        if shutil.which("ffmpeg") is None:
            venv_dir = Path(profile.venv_dir)
            ffmpeg_bins = venv_dir / "Lib" / "site-packages" / "imageio_ffmpeg" / "binaries"
            if ffmpeg_bins.exists():
                scripts_dir = venv_dir / "Scripts"
                ffmpeg_alias = scripts_dir / "ffmpeg.exe"
                if not ffmpeg_alias.exists():
                    for candidate in ffmpeg_bins.glob("ffmpeg*.exe"):
                        try:
                            scripts_dir.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(candidate, ffmpeg_alias)
                        except OSError:
                            pass
                        break
                env["PATH"] = f"{scripts_dir}{os.pathsep}{ffmpeg_bins}{os.pathsep}{env.get('PATH', '')}"

        workspace = Path(profile.workspace_dir)
        env_file = workspace / ".env"
        if env_file.exists():
            for k, v in parse_env_file(env_file).items():
                if v:
                    env[k] = v

        for k, v in profile.env_vars.items():
            if k.strip():
                env[k.strip()] = v
        return env

    def start_bot(self, profile: BotProfile) -> None:
        """Start the given bot in a background subprocess."""
        bot_id = profile.id
        with self._lock:
            if self.is_running(bot_id):
                return
            self._stop_requested[bot_id] = False
            self._profiles[bot_id] = profile
            status = self._statuses.setdefault(bot_id, BotRuntimeStatus(bot_id=bot_id))
            status.restart_count = 0

        self._launch_process(profile)

    def _launch_process(self, profile: BotProfile) -> None:
        bot_id = profile.id
        self._set_state(bot_id, "starting")
        cmd = self._build_command(profile)
        env = self._build_env(profile)
        workspace = Path(profile.workspace_dir)

        self._emit_log(bot_id, f"[HL Bot Online] Launching: {' '.join(cmd)}")
        proc = subprocess.Popen(
            cmd,
            cwd=str(workspace),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=_subprocess_flags(),
        )
        with self._lock:
            self._processes[bot_id] = proc
            status = self._statuses.setdefault(bot_id, BotRuntimeStatus(bot_id=bot_id))
            status.started_at = time.time()

        self._set_state(bot_id, "running", pid=proc.pid)

        reader = threading.Thread(
            target=self._monitor_process,
            args=(bot_id, proc),
            daemon=True,
            name=f"BotMonitor-{bot_id}",
        )
        reader.start()

    def _monitor_process(self, bot_id: str, proc: subprocess.Popen[str]) -> None:
        try:
            if proc.stdout is not None:
                for raw_line in proc.stdout:
                    line = raw_line.rstrip("\r\n")
                    if line:
                        self._emit_log(bot_id, line)
        except Exception as exc:  # noqa: BLE001
            self._emit_log(bot_id, f"[HL Bot Online] Log stream error: {exc}")
        finally:
            if proc.stdout is not None:
                try:
                    proc.stdout.close()
                except OSError:
                    pass

        exit_code = proc.wait()
        with self._lock:
            current_proc = self._processes.get(bot_id)
            if current_proc is proc:
                self._processes.pop(bot_id, None)
            stop_requested = self._stop_requested.get(bot_id, False)
            profile = self._profiles.get(bot_id)
            status = self._statuses.setdefault(bot_id, BotRuntimeStatus(bot_id=bot_id))

        self._emit_log(bot_id, f"[HL Bot Online] Process exited with code {exit_code}.")

        if stop_requested or profile is None:
            self._set_state(bot_id, "stopped", pid=None, exit_code=exit_code)
            return

        if exit_code != 0 and profile.auto_restart and status.restart_count < 5:
            status.restart_count += 1
            delay = min(3 * status.restart_count, 15)
            self._set_state(bot_id, "restarting", pid=None, exit_code=exit_code)
            self._emit_log(
                bot_id,
                f"[HL Bot Online] Bot crashed. Auto-restarting in {delay}s (attempt {status.restart_count}/5)...",
            )
            for _ in range(delay * 10):
                if self._stop_requested.get(bot_id, False):
                    self._set_state(bot_id, "stopped", pid=None, exit_code=exit_code)
                    return
                time.sleep(0.1)
            try:
                self._launch_process(profile)
            except Exception as exc:  # noqa: BLE001
                self._emit_log(bot_id, f"[HL Bot Online] Restart failed: {exc}")
                self._set_state(bot_id, "error", pid=None, exit_code=exit_code)
            return

        final_state = "stopped" if exit_code == 0 else "error"
        self._set_state(bot_id, final_state, pid=None, exit_code=exit_code)

    def stop_bot(self, bot_id: str, timeout: float = 5.0) -> None:
        """Stop a running bot and any child processes cleanly."""
        with self._lock:
            self._stop_requested[bot_id] = True
            proc = self._processes.get(bot_id)

        if proc is None or proc.poll() is not None:
            self._set_state(bot_id, "stopped", pid=None)
            return

        self._emit_log(bot_id, "[HL Bot Online] Stopping bot...")
        self._terminate_tree(proc, timeout=timeout)
        self._set_state(bot_id, "stopped", pid=None)

    def _terminate_tree(self, proc: subprocess.Popen[str], timeout: float) -> None:
        try:
            import psutil

            parent = psutil.Process(proc.pid)
            children = parent.children(recursive=True)
            for child in children:
                try:
                    child.terminate()
                except psutil.Error:
                    pass
            parent.terminate()
            _, alive = psutil.wait_procs([parent, *children], timeout=timeout)
            for p in alive:
                try:
                    p.kill()
                except psutil.Error:
                    pass
            return
        except Exception:  # noqa: BLE001
            pass

        try:
            proc.terminate()
            proc.wait(timeout=timeout)
        except Exception:  # noqa: BLE001
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=_subprocess_flags(),
                )
            else:
                proc.kill()

    def restart_bot(self, profile: BotProfile) -> None:
        self.stop_bot(profile.id)
        self.start_bot(profile)

    def stop_all(self) -> None:
        for bot_id in self.running_bot_ids():
            self.stop_bot(bot_id)
