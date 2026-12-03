"""Automatic dependency detection and virtual environment installation."""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set

LogCallback = Callable[[str], None]

# Mapping from Python import top-level name -> PyPI package name
IMPORT_TO_PYPI: Dict[str, str] = {
    "discord": "discord.py",
    "nextcord": "nextcord",
    "disnake": "disnake",
    "hikari": "hikari",
    "lightbulb": "hikari-lightbulb",
    "interactions": "discord-py-interactions",
    "dotenv": "python-dotenv",
    "PIL": "Pillow",
    "yaml": "PyYAML",
    "cv2": "opencv-python",
    "bs4": "beautifulsoup4",
    "sklearn": "scikit-learn",
    "nacl": "PyNaCl",
    "aiohttp": "aiohttp",
    "requests": "requests",
    "psutil": "psutil",
    "yt_dlp": "yt-dlp",
    "youtube_dl": "youtube-dl",
    "aiosqlite": "aiosqlite",
    "pymongo": "pymongo",
    "motor": "motor",
    "redis": "redis",
    "sqlalchemy": "SQLAlchemy",
    "colorama": "colorama",
    "pydantic": "pydantic",
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
    "flask": "Flask",
    "httpx": "httpx",
    "openai": "openai",
    "google": "google-genai",
    "anthropic": "anthropic",
    "toml": "toml",
    "pytz": "pytz",
    "dateutil": "python-dateutil",
    "lxml": "lxml",
    "matplotlib": "matplotlib",
    "numpy": "numpy",
    "pandas": "pandas",
    "asyncpg": "asyncpg",
    "aiomysql": "aiomysql",
    "rich": "rich",
    "loguru": "loguru",
    "apscheduler": "APScheduler",
}

SKIP_SCAN_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache"}


@dataclass
class DependencyPlan:
    """Detected runtime and dependency install plan for a bot project."""

    runtime: str  # "python" | "node"
    requirements_file: Optional[Path]
    packages: List[str]
    source: str  # "requirements.txt" | "pyproject.toml" | "ast-scan" | "package.json" | "none"


def _emit(log: Optional[LogCallback], msg: str) -> None:
    if log is not None:
        log(msg)


def _subprocess_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _stdlib_modules() -> Set[str]:
    names: Set[str] = set(getattr(sys, "stdlib_module_names", set()))
    names.update(sys.builtin_module_names)
    # Extra common stdlib names for older Python compatibility
    names.update({
        "asyncio", "collections", "concurrent", "contextlib", "copy", "csv",
        "ctypes", "dataclasses", "datetime", "decimal", "enum", "functools",
        "glob", "hashlib", "hmac", "html", "http", "importlib", "inspect",
        "io", "itertools", "json", "logging", "math", "multiprocessing", "os",
        "pathlib", "pickle", "platform", "queue", "random", "re", "shutil",
        "signal", "socket", "sqlite3", "ssl", "statistics", "string",
        "subprocess", "sys", "tempfile", "textwrap", "threading", "time",
        "tkinter", "traceback", "typing", "unittest", "urllib", "uuid",
        "warnings", "weakref", "xml", "zipfile", "zlib",
    })
    return names


def _local_module_names(project_dir: Path) -> Set[str]:
    names: Set[str] = set()
    for item in project_dir.iterdir():
        if item.name in SKIP_SCAN_DIRS:
            continue
        if item.is_file() and item.suffix == ".py":
            names.add(item.stem)
        elif item.is_dir() and (item / "__init__.py").exists():
            names.add(item.name)
    return names


def _parse_requirements_txt(req_file: Path) -> List[str]:
    packages: List[str] = []
    for raw_line in req_file.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("-r") or line.startswith("--"):
            continue
        line = line.split(" #", 1)[0].strip()
        if line:
            packages.append(line)
    return packages


def _parse_pyproject_dependencies(pyproject_file: Path) -> List[str]:
    text = pyproject_file.read_text(encoding="utf-8", errors="replace")
    # Try Python 3.11+ tomllib if available, else regex extraction
    try:
        import tomllib  # type: ignore[import-not-found]
        data = tomllib.loads(text)
        deps = data.get("project", {}).get("dependencies", [])
        if isinstance(deps, list) and deps:
            return [str(d).strip() for d in deps if str(d).strip()]
    except Exception:  # noqa: BLE001
        pass

    match = re.search(r"dependencies\s*=\s*\[(.*?)\]", text, re.DOTALL)
    if not match:
        return []
    items = re.findall(r'["\']([^"\']+)["\']', match.group(1))
    return [item.strip() for item in items if item.strip()]


def scan_python_imports(project_dir: Path) -> List[str]:
    """Scan .py files in project_dir and return inferred PyPI package names."""
    stdlib = _stdlib_modules()
    local_mods = _local_module_names(project_dir)
    discovered: List[str] = []
    seen: Set[str] = set()

    for root, dirs, files in os.walk(project_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_SCAN_DIRS]
        for filename in files:
            if not filename.endswith(".py"):
                continue
            file_path = Path(root) / filename
            try:
                source = file_path.read_text(encoding="utf-8", errors="replace")
                tree = ast.parse(source, filename=str(file_path))
            except (OSError, SyntaxError):
                continue

            for node in ast.walk(tree):
                mod_name: Optional[str] = None
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        mod_name = alias.name.split(".", 1)[0]
                        _record_import(mod_name, stdlib, local_mods, seen, discovered)
                elif isinstance(node, ast.ImportFrom):
                    if node.level == 0 and node.module:
                        mod_name = node.module.split(".", 1)[0]
                        _record_import(mod_name, stdlib, local_mods, seen, discovered)

    return discovered


def _record_import(
    mod_name: str,
    stdlib: Set[str],
    local_mods: Set[str],
    seen: Set[str],
    discovered: List[str],
) -> None:
    if not mod_name or mod_name in stdlib or mod_name in local_mods or mod_name.startswith("_"):
        return
    pkg = IMPORT_TO_PYPI.get(mod_name, mod_name)
    key = pkg.lower()
    if key not in seen:
        seen.add(key)
        discovered.append(pkg)


def detect_dependencies(project_dir: Path) -> DependencyPlan:
    """Detect runtime and dependencies for a bot directory."""
    req_file = project_dir / "requirements.txt"
    if req_file.exists():
        pkgs = _parse_requirements_txt(req_file)
        return DependencyPlan(
            runtime="python",
            requirements_file=req_file,
            packages=pkgs,
            source="requirements.txt",
        )

    pyproject = project_dir / "pyproject.toml"
    if pyproject.exists():
        pkgs = _parse_pyproject_dependencies(pyproject)
        if pkgs:
            return DependencyPlan(
                runtime="python",
                requirements_file=None,
                packages=pkgs,
                source="pyproject.toml",
            )

    has_py = any(
        p.suffix == ".py"
        for p in project_dir.rglob("*.py")
        if not any(part in SKIP_SCAN_DIRS for part in p.parts)
    )
    if has_py:
        pkgs = scan_python_imports(project_dir)
        return DependencyPlan(
            runtime="python",
            requirements_file=None,
            packages=pkgs,
            source="ast-scan" if pkgs else "none",
        )

    pkg_json = project_dir / "package.json"
    if pkg_json.exists():
        return DependencyPlan(
            runtime="node",
            requirements_file=pkg_json,
            packages=[],
            source="package.json",
        )

    return DependencyPlan(runtime="python", requirements_file=None, packages=[], source="none")


def find_system_python() -> str:
    """Locate a non-frozen Python interpreter capable of creating virtualenvs."""
    if not getattr(sys, "frozen", False):
        return sys.executable
    for candidate in ("python", "python3"):
        found = shutil.which(candidate)
        if found:
            return found
    py_launcher = shutil.which("py")
    if py_launcher:
        return py_launcher
    raise RuntimeError("Python interpreter not found on PATH. Please install Python 3.10+.")


def get_venv_python(venv_dir: Path) -> Path:
    """Return path to the Python binary inside venv_dir."""
    if sys.platform == "win32":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def _run_streaming(
    cmd: List[str],
    cwd: Path,
    log: Optional[LogCallback] = None,
) -> tuple[int, str]:
    _emit(log, f"> {' '.join(cmd)}")
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_subprocess_flags(),
    )
    captured: List[str] = []
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            cleaned = line.rstrip("\r\n")
            if cleaned:
                captured.append(cleaned)
                _emit(log, cleaned)
    finally:
        if proc.stdout is not None:
            try:
                proc.stdout.close()
            except OSError:
                pass
    return proc.wait(), "\n".join(captured)


def _pip_install_with_binary_preference(
    venv_python: Path,
    install_args: List[str],
    cwd: Path,
    log: Optional[LogCallback] = None,
) -> None:
    """Install packages preferring prebuilt wheels to avoid MSVC/Rust build failures."""
    rc, output = _run_streaming(
        [str(venv_python), "-m", "pip", "install", "--prefer-binary", *install_args],
        cwd=cwd,
        log=log,
    )
    if rc == 0:
        return

    lower_out = output.lower()
    build_failure = any(
        sig in lower_out
        for sig in ("failed building wheel", "link.exe", "microsoft visual c++", "maturin failed")
    )
    if build_failure:
        _emit(log, "[HL Bot Online] Build toolchain missing; retrying with prebuilt binary wheels (--only-binary=:all:)...")
        rc2, output2 = _run_streaming(
            [str(venv_python), "-m", "pip", "install", "--only-binary=:all:", *install_args],
            cwd=cwd,
            log=log,
        )
        if rc2 == 0:
            return
        raise RuntimeError(
            f"pip install failed (exit code {rc2}). Some packages require Microsoft C++ Build Tools "
            "(https://visualstudio.microsoft.com/visual-cpp-build-tools/)."
        )

    raise RuntimeError(f"pip install failed with exit code {rc}.")


def install_dependencies(
    project_dir: Path,
    venv_dir: Path,
    log: Optional[LogCallback] = None,
) -> DependencyPlan:
    """Create isolated environment (if Python) and install detected dependencies."""
    plan = detect_dependencies(project_dir)

    if plan.runtime == "node":
        npm = shutil.which("npm")
        if not npm:
            raise RuntimeError("Node.js project detected, but 'npm' was not found on PATH.")
        _emit(log, "Detected Node.js bot (package.json). Running npm install...")
        rc, _ = _run_streaming([npm, "install"], cwd=project_dir, log=log)
        if rc != 0:
            raise RuntimeError(f"npm install failed with exit code {rc}.")
        _emit(log, "Node.js dependencies installed successfully.")
        return plan

    venv_python = get_venv_python(venv_dir)
    if not venv_python.exists():
        base_python = find_system_python()
        _emit(log, f"Creating virtual environment in {venv_dir}...")
        cmd = [base_python, "-m", "venv", str(venv_dir)]
        if Path(base_python).stem.lower() == "py":
            cmd = [base_python, "-3", "-m", "venv", str(venv_dir)]
        rc, _ = _run_streaming(cmd, cwd=project_dir, log=log)
        if rc != 0 or not venv_python.exists():
            raise RuntimeError("Failed to create Python virtual environment.")

    # Upgrade bundled venv pip so modern wheel tags (e.g. davey/PyNaCl) resolve cleanly
    _emit(log, "Ensuring virtual environment pip is up to date...")
    _run_streaming(
        [str(venv_python), "-m", "pip", "install", "--upgrade", "pip", "--quiet"],
        cwd=project_dir,
        log=log,
    )

    if plan.requirements_file and plan.requirements_file.name == "requirements.txt":
        _emit(log, f"Installing dependencies from {plan.requirements_file.name}...")
        _pip_install_with_binary_preference(
            venv_python,
            ["-r", str(plan.requirements_file)],
            cwd=project_dir,
            log=log,
        )
    elif plan.packages:
        _emit(log, f"Installing {len(plan.packages)} detected package(s): {', '.join(plan.packages)}")
        _pip_install_with_binary_preference(
            venv_python,
            plan.packages,
            cwd=project_dir,
            log=log,
        )
        # Persist inferred requirements.txt if none existed
        generated_req = project_dir / "requirements.txt"
        if not generated_req.exists():
            generated_req.write_text("\n".join(plan.packages) + "\n", encoding="utf-8")
            _emit(log, "Generated requirements.txt from detected imports.")
    else:
        _emit(log, "No external third-party dependencies detected; virtual environment is ready.")

    _emit(log, "Dependency setup complete.")
    return plan
