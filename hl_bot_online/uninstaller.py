"""Complete uninstaller for HL Bot Online."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from hl_bot_online import REGISTRY_APP_KEY, REGISTRY_RUN_VALUE_NAME
from hl_bot_online.bot_runner import BotProcessManager
from hl_bot_online.config import get_app_data_dir
from hl_bot_online.startup import get_project_root, remove_shortcuts, set_startup_enabled


@dataclass
class UninstallReport:
    """Summary of items removed during uninstallation."""

    stopped_bots: int = 0
    startup_removed: bool = False
    registry_removed: bool = False
    shortcuts_removed: List[str] = field(default_factory=list)
    data_dir_removed: Optional[str] = None
    install_dir_scheduled_removal: Optional[str] = None
    errors: List[str] = field(default_factory=list)


def _kill_stray_bot_processes(data_dir: Path) -> int:
    """Terminate any Python/Node processes running out of data_dir."""
    killed = 0
    try:
        import psutil
    except ImportError:
        return 0

    data_prefix = str(data_dir.resolve()).lower()
    current_pid = os.getpid()
    for proc in psutil.process_iter(["pid", "exe", "cmdline"]):
        try:
            if proc.info["pid"] == current_pid:
                continue
            exe = (proc.info.get("exe") or "").lower()
            cmdline = " ".join(proc.info.get("cmdline") or []).lower()
            if data_prefix in exe or data_prefix in cmdline:
                proc.kill()
                killed += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
    return killed


def _remove_app_registry_key() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REGISTRY_APP_KEY)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


def _schedule_install_dir_cleanup(install_dir: Path) -> None:
    """Spawn a detached Windows cmd script to delete install_dir after this process exits."""
    if sys.platform != "win32":
        return
    resolved = str(install_dir.resolve())
    # Wait briefly for Python/exe file locks to release, then remove directory
    cmd_line = f'timeout /t 2 /nobreak >nul & rmdir /s /q "{resolved}"'
    subprocess.Popen(
        ["cmd.exe", "/c", cmd_line],
        cwd=os.environ.get("TEMP", "C:\\"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0),
    )


def perform_uninstall(
    process_manager: Optional[BotProcessManager] = None,
    data_dir: Optional[Path] = None,
    remove_app_files: bool = False,
    install_dir: Optional[Path] = None,
    run_value_name: str = REGISTRY_RUN_VALUE_NAME,
    dry_run: bool = False,
) -> UninstallReport:
    """Completely uninstall HL Bot Online from the system."""
    report = UninstallReport()
    target_data_dir = Path(data_dir) if data_dir else get_app_data_dir()

    # 1. Stop running bots
    if process_manager is not None:
        running = process_manager.running_bot_ids()
        if not dry_run:
            process_manager.stop_all()
        report.stopped_bots += len(running)

    if not dry_run:
        report.stopped_bots += _kill_stray_bot_processes(target_data_dir)

    # 2. Remove Windows startup registry entry
    try:
        if not dry_run:
            set_startup_enabled(False, value_name=run_value_name)
        report.startup_removed = True
    except Exception as exc:  # noqa: BLE001
        report.errors.append(f"Startup entry removal failed: {exc}")

    # 3. Remove app registry key
    if not dry_run:
        report.registry_removed = _remove_app_registry_key()

    # 4. Remove Start Menu and Desktop shortcuts
    if not dry_run:
        removed_lnks = remove_shortcuts()
        report.shortcuts_removed = [str(p) for p in removed_lnks]

    # 5. Remove persistent application data (bots, venvs, configs, logs)
    if target_data_dir.exists():
        if not dry_run:
            try:
                shutil.rmtree(target_data_dir)
                report.data_dir_removed = str(target_data_dir)
            except Exception as exc:  # noqa: BLE001
                report.errors.append(f"Failed to remove data directory '{target_data_dir}': {exc}")
        else:
            report.data_dir_removed = str(target_data_dir)

    # 6. Optionally schedule deletion of the application directory itself
    if remove_app_files:
        app_root = Path(install_dir) if install_dir else get_project_root()
        if app_root.exists():
            if not dry_run:
                _schedule_install_dir_cleanup(app_root)
            report.install_dir_scheduled_removal = str(app_root)

    return report
