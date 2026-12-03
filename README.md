# HL Bot Online

**HL Bot Online** is a lightweight Windows desktop Discord Bot Manager built in Python.  
Repository: https://github.com/hansrajlabsofficial/HL-Bot-Online  
Discord: https://discord.gg/NVFeE5ygF2

## Features

- **Simple Dashboard UI**: Clean dark-themed Tkinter interface to manage one or multiple Discord bots.
- **GitHub & Local Import**:
  - Import directly from a **GitHub URL** (uses `git clone` or automatic GitHub ZIP download fallback).
  - Upload **local folders, Python scripts, or `.zip` archives**.
- **Automatic Dependency Installation**:
  - Detects `requirements.txt`, `pyproject.toml`, `package.json` (Node.js), or scans Python imports via AST to infer PyPI packages (`discord` → `discord.py`, `dotenv` → `python-dotenv`, etc.).
  - Creates an isolated `.venv` per bot and installs dependencies automatically with live console streaming.
- **Automatic Settings & Entrypoint Detection**:
  - Automatically detects bot entrypoints (`bot.py`, `main.py`, `run.py`, etc.).
  - Scans `.env`, `.env.example`, `config.json`, and `os.getenv(...)` / `os.environ[...]` calls to surface tokens and settings in an interactive `.env` editor.
- **Background System Tray Icon**:
  - Minimizes to the Windows system tray (`pystray` with a built-in pure-Win32 `ctypes` fallback) so bots keep running silently in the background.
- **Launch on Windows Startup**:
  - One-click toggle in Settings using `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` (`--minimized`).
- **GitHub Releases Version Checker**:
  - Checks `https://api.github.com/repos/hansrajlabsofficial/HL-Bot-Online/releases/latest` for newer versions, displays release notes, and downloads release assets.
- **Complete Uninstaller**:
  - Built-in **Uninstall App** button (or `python main.py --uninstall` / `uninstall.bat`) stops all running bots, removes Windows startup registry entries, deletes Desktop/Start Menu shortcuts, removes `%LOCALAPPDATA%\HL Bot Online`, and optionally deletes the application folder.

## Quick Start

```powershell
python -m pip install -r requirements.txt
python main.py
```

### CLI Options

```text
python main.py --minimized         Start hidden in the system tray
python main.py --version           Print version and exit
python main.py --check-update      Check GitHub Releases for updates
python main.py --uninstall         Run complete uninstaller
```

## Building a Standalone Windows Executable

Run `build_exe.bat` or:

```powershell
python -m PyInstaller --noconfirm --onefile --windowed --icon "hl_bot_online\assets\app_icon.ico" --add-data "hl_bot_online\assets;hl_bot_online\assets" --name "HL Bot Online" main.py
```
