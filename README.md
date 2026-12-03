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
- **Interactive Bot Shell**: Run commands (`pip list`, `python --version`, `git status`, `ll`, etc.) directly inside each bot's workspace and `.venv`.
- **Live App Resource Monitor**: Tracks live **CPU, RAM, GPU, Disk, and Network** usage strictly for HL Bot Online and its managed bots with a real-time sparkline chart.
- **Custom & Animated Backgrounds**: 4 built-in wallpapers, **Upload Background**, **Add Background URL**, theme presets (`Obsidian Navy`, `Cyber Emerald`, `Discord Slate`, `Midnight Violet`), and animated particles across the full application window.
- **Streamer Mode**: One-click toggle that hides the app from Discord/OBS live streams (`WDA_EXCLUDEFROMCAPTURE`) and masks `.env` values, tokens, webhooks, and local paths with `***`.
- **Report a Problem**: Built-in **Report Bug** dialog to submit username, optional Project GitHub URL, problem description, and optional log excerpt to Discord support.
- **Background System Tray Icon**:
  - Minimizes to the Windows system tray (`pystray` with a built-in pure-Win32 `ctypes` fallback) so bots keep running silently in the background.
- **Launch on Windows Startup**:
  - One-click toggle in Settings using `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` (`--minimized`).
- **GitHub Releases Version Checker**:
  - Checks `https://api.github.com/repos/hansrajlabsofficial/HL-Bot-Online/releases/latest` for newer versions, displays release notes, and downloads release assets.
- **Complete Uninstaller**:
  - Built-in **Uninstall App** button (or `python main.py --uninstall` / `uninstall.bat`) stops all running bots, removes Windows startup registry entries, deletes Desktop/Start Menu shortcuts, removes `%LOCALAPPDATA%\HL Bot Online`, and optionally deletes the application folder.

## Screenshots

### Welcome Dashboard (GitHub & Local Import)
![Welcome Dashboard](docs/screenshots/welcome-dashboard.jpg)

### Live App Resource Monitor
![App Resource Monitor](docs/screenshots/app-monitor.png)

### Bot Configuration (`.env`)
![Bot Configuration](docs/screenshots/bot-config.png)

### Interactive Bot Shell
![Interactive Bot Shell](docs/screenshots/bot-shell.png)

### Select Background & Theme
![Select Background & Theme](docs/screenshots/background-selector.png)

### Settings & Streamer Mode
![HL Bot Online Settings](docs/screenshots/settings-dialog.png)

### Report a Problem
![Report a Problem](docs/screenshots/report-problem.png)

## Prerequisites & Setup Requirements

- **Operating System**: Windows 10 / 11
- **Python**: Python 3.10 or newer (ensure **Add Python to PATH** is checked during installation)
- **Microsoft C++ Build Tools *(Mandatory for Voice & Music Bots)***:
  For full bot support—including **voice and music bot features**—you must **manually download and install the Microsoft C++ Build Tools** from the official Microsoft Visual Studio website:

  👉 **Download here**: [Microsoft Visual Studio C++ Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/)

  **Why this is required:** Discord's voice encryption protocol (used by voice packages such as `PyNaCl` / `libsodium` and Discord voice encryption bindings) relies on native C/C++ extensions. Without the MSVC C++ compiler and Windows SDK installed, `pip` cannot compile or install these voice dependencies for your bots.

  **How to install:**
  1. Download and run the **Build Tools for Visual Studio** installer from the link above.
  2. In the **Workloads** tab, check **Desktop development with C++** (ensuring MSVC build tools and the Windows 10/11 SDK are selected).
  3. Complete the installation and restart **HL Bot Online** (or your terminal) before importing or starting a voice/music bot.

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

---

**Owner:** VAGHELA HANSRAJ SINH  
[GitHub](https://github.com/hansrajlabsofficial) · [Discord](https://discord.gg/NVFeE5ygF2)  
© 2026 | Developed by HL-Hansraj-Labs | All Rights Reserved.
