"""Windows startup registry and shortcut management for HL Bot Online."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import List

from hl_bot_online import APP_NAME, REGISTRY_RUN_VALUE_NAME

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def get_project_root() -> Path:
    """Return the application installation/source root directory."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def build_startup_command(minimized: bool = True) -> str:
    """Build the command line executed when Windows starts."""
    flag = " --minimized" if minimized else ""
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}"{flag}'

    main_script = get_project_root() / "main.py"
    exe = Path(sys.executable).resolve()
    pythonw = exe.with_name("pythonw.exe")
    runner = pythonw if pythonw.exists() else exe
    return f'"{runner}" "{main_script}"{flag}'


def is_startup_enabled(
    value_name: str = REGISTRY_RUN_VALUE_NAME,
    key_path: str = RUN_KEY_PATH,
) -> bool:
    """Return True if the Windows Run registry entry is present."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, value_name)
            return bool(val)
    except FileNotFoundError:
        return False
    except OSError:
        return False


def set_startup_enabled(
    enabled: bool,
    command: str | None = None,
    value_name: str = REGISTRY_RUN_VALUE_NAME,
    key_path: str = RUN_KEY_PATH,
) -> bool:
    """Enable or disable automatic launch on Windows startup."""
    if sys.platform != "win32":
        return False
    import winreg

    if enabled:
        cmd = command or build_startup_command(minimized=True)
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, cmd)
        return True

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, value_name)
    except FileNotFoundError:
        pass
    return False


def get_shortcut_paths() -> List[Path]:
    """Return standard Windows Start Menu and Desktop shortcut paths."""
    paths: List[Path] = []
    if sys.platform != "win32":
        return paths
    app_data = os.environ.get("APPDATA")
    if app_data:
        paths.append(
            Path(app_data) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{APP_NAME}.lnk"
        )
    desktop = Path.home() / "Desktop"
    paths.append(desktop / f"{APP_NAME}.lnk")
    return paths


def create_shortcut(target_lnk: Path, working_dir: Path | None = None, minimized: bool = False) -> None:
    """Create a Windows .lnk shortcut pointing to HL Bot Online."""
    if sys.platform != "win32":
        return
    target_lnk.parent.mkdir(parents=True, exist_ok=True)
    work_dir = working_dir or get_project_root()

    if getattr(sys, "frozen", False):
        target_path = str(Path(sys.executable).resolve())
        arguments = "--minimized" if minimized else ""
    else:
        exe = Path(sys.executable).resolve()
        pythonw = exe.with_name("pythonw.exe")
        target_path = str(pythonw if pythonw.exists() else exe)
        main_script = get_project_root() / "main.py"
        arguments = f'"{main_script}"' + (" --minimized" if minimized else "")

    from hl_bot_online.tray import ensure_app_icon_file

    icon_path = str(ensure_app_icon_file())
    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut('{str(target_lnk).replace(chr(39), chr(39)*2)}'); "
        f"$sc.TargetPath = '{target_path.replace(chr(39), chr(39)*2)}'; "
        f"$sc.Arguments = '{arguments.replace(chr(39), chr(39)*2)}'; "
        f"$sc.WorkingDirectory = '{str(work_dir).replace(chr(39), chr(39)*2)}'; "
        f"$sc.IconLocation = '{icon_path.replace(chr(39), chr(39)*2)},0'; "
        f"$sc.Description = '{APP_NAME} Discord Bot Manager'; "
        "$sc.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        check=False,
    )


def remove_shortcuts() -> List[Path]:
    """Delete HL Bot Online shortcuts if they exist and return removed paths."""
    removed: List[Path] = []
    for lnk in get_shortcut_paths():
        if lnk.exists():
            try:
                lnk.unlink()
                removed.append(lnk)
            except OSError:
                pass
    return removed
