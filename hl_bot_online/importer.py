"""Bot importer for GitHub repositories and local files/folders/archives."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, List, Optional
from urllib.parse import urlparse

LogCallback = Callable[[str], None]

IGNORE_DIR_NAMES = {".git", "__pycache__", ".venv", "venv", "node_modules", ".mypy_cache", ".pytest_cache"}


@dataclass(frozen=True)
class GitHubRepoRef:
    """Parsed reference to a GitHub repository."""

    owner: str
    repo: str
    branch: Optional[str] = None

    @property
    def clone_url(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}.git"

    @property
    def web_url(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}"

    @property
    def api_url(self) -> str:
        return f"https://api.github.com/repos/{self.owner}/{self.repo}"


def parse_github_url(raw_url: str) -> GitHubRepoRef:
    """Parse a GitHub URL or 'owner/repo' shorthand into a GitHubRepoRef."""
    text = raw_url.strip()
    if not text:
        raise ValueError("GitHub URL cannot be empty.")

    # Handle owner/repo shorthand
    if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", text):
        owner, repo = text.split("/", 1)
        repo = repo[:-4] if repo.endswith(".git") else repo
        return GitHubRepoRef(owner=owner, repo=repo)

    if not re.match(r"^https?://", text, re.IGNORECASE):
        text = "https://" + text

    parsed = urlparse(text)
    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host != "github.com":
        raise ValueError(f"Only github.com URLs are supported (got '{parsed.netloc}').")

    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        raise ValueError("Invalid GitHub repository URL. Expected https://github.com/<owner>/<repo>.")

    owner = parts[0]
    repo = parts[1][:-4] if parts[1].endswith(".git") else parts[1]
    if not owner or not repo:
        raise ValueError("Invalid GitHub owner or repository name.")

    branch: Optional[str] = None
    if len(parts) >= 4 and parts[2] in ("tree", "blob"):
        branch = "/".join(parts[3:])

    return GitHubRepoRef(owner=owner, repo=repo, branch=branch)


def _emit(log: Optional[LogCallback], msg: str) -> None:
    if log is not None:
        log(msg)


def _subprocess_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> None:
    """Extract a zip archive while blocking path traversal (Zip Slip)."""
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            member_path = (dest_resolved / member.filename).resolve()
            if not (member_path == dest_resolved or str(member_path).startswith(str(dest_resolved) + os.sep)):
                raise ValueError(f"Unsafe path in zip archive: {member.filename}")
        zf.extractall(dest_resolved)


def _unwrap_single_root_dir(target_dir: Path) -> None:
    """If target_dir contains only a single subdirectory, move its contents up."""
    entries = list(target_dir.iterdir())
    if len(entries) == 1 and entries[0].is_dir():
        inner = entries[0]
        for child in list(inner.iterdir()):
            dest = target_dir / child.name
            if dest.exists():
                if dest.is_dir():
                    shutil.rmtree(dest)
                else:
                    dest.unlink()
            shutil.move(str(child), str(dest))
        inner.rmdir()


def _detect_default_branch(ref: GitHubRepoRef) -> Optional[str]:
    req = urllib.request.Request(
        ref.api_url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "HL-Bot-Online/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            branch = data.get("default_branch")
            if isinstance(branch, str) and branch.strip():
                return branch.strip()
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        pass
    return None


def _download_github_zip(ref: GitHubRepoRef, dest_dir: Path, log: Optional[LogCallback] = None) -> str:
    """Download and extract a GitHub repo archive without requiring git."""
    candidates: List[str] = []
    if ref.branch:
        candidates.append(ref.branch)
    else:
        detected = _detect_default_branch(ref)
        if detected:
            candidates.append(detected)
        for fallback in ("main", "master"):
            if fallback not in candidates:
                candidates.append(fallback)

    last_error: Optional[Exception] = None
    for branch in candidates:
        archive_url = f"https://github.com/{ref.owner}/{ref.repo}/archive/refs/heads/{branch}.zip"
        _emit(log, f"Downloading archive from {archive_url}...")
        req = urllib.request.Request(archive_url, headers={"User-Agent": "HL-Bot-Online/1.0"})
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                zip_file = Path(tmp_dir) / "repo.zip"
                with urllib.request.urlopen(req, timeout=30) as resp:
                    zip_file.write_bytes(resp.read())
                extract_tmp = Path(tmp_dir) / "extracted"
                extract_tmp.mkdir(parents=True, exist_ok=True)
                _safe_extract_zip(zip_file, extract_tmp)
                _unwrap_single_root_dir(extract_tmp)
                _copy_tree_contents(extract_tmp, dest_dir)
            _emit(log, f"Downloaded and extracted branch '{branch}'.")
            return branch
        except Exception as exc:  # noqa: BLE001
            last_error = exc

    raise RuntimeError(
        f"Failed to download repository '{ref.owner}/{ref.repo}' from GitHub: {last_error}"
    )


def _copy_tree_contents(src_dir: Path, dest_dir: Path) -> None:
    """Copy contents of src_dir into dest_dir, ignoring cache/venv folders."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    for item in src_dir.iterdir():
        if item.name in IGNORE_DIR_NAMES:
            continue
        target = dest_dir / item.name
        if item.is_dir():
            shutil.copytree(
                item,
                target,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns(*IGNORE_DIR_NAMES),
            )
        else:
            shutil.copy2(item, target)


def import_from_github(
    github_url: str,
    dest_dir: Path,
    log: Optional[LogCallback] = None,
) -> GitHubRepoRef:
    """Clone or download a GitHub repository into dest_dir."""
    ref = parse_github_url(github_url)
    dest_dir.mkdir(parents=True, exist_ok=True)

    git_exe = shutil.which("git")
    if git_exe:
        cmd = [git_exe, "clone", "--depth", "1"]
        if ref.branch:
            cmd.extend(["-b", ref.branch])
        cmd.extend([ref.clone_url, str(dest_dir)])
        _emit(log, f"Running: {' '.join(cmd)}")
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_subprocess_flags(),
        )
        if proc.stdout:
            for line in proc.stdout.splitlines():
                _emit(log, line)
        if proc.returncode == 0:
            detected_branch = ref.branch or _read_git_branch(git_exe, dest_dir)
            return GitHubRepoRef(owner=ref.owner, repo=ref.repo, branch=detected_branch)
        _emit(log, "git clone failed; falling back to GitHub ZIP download...")
        # Clean partial clone before zip fallback
        for child in list(dest_dir.iterdir()):
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)

    branch = _download_github_zip(ref, dest_dir, log=log)
    return GitHubRepoRef(owner=ref.owner, repo=ref.repo, branch=branch)


def _read_git_branch(git_exe: str, repo_dir: Path) -> Optional[str]:
    proc = subprocess.run(
        [git_exe, "-C", str(repo_dir), "rev-parse", "--abbrev-ref", "HEAD"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        creationflags=_subprocess_flags(),
    )
    if proc.returncode == 0:
        branch = proc.stdout.strip()
        return branch if branch and branch != "HEAD" else None
    return None


def update_github_bot(
    github_url: str,
    dest_dir: Path,
    log: Optional[LogCallback] = None,
) -> None:
    """Update an already-imported GitHub bot while preserving local .env and config."""
    env_backup: Optional[bytes] = None
    env_file = dest_dir / ".env"
    if env_file.exists():
        env_backup = env_file.read_bytes()

    git_exe = shutil.which("git")
    if git_exe and (dest_dir / ".git").exists():
        _emit(log, "Pulling latest commits from GitHub...")
        proc = subprocess.run(
            [git_exe, "-C", str(dest_dir), "pull", "--ff-only"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_subprocess_flags(),
        )
        if proc.stdout:
            for line in proc.stdout.splitlines():
                _emit(log, line)
        if proc.returncode == 0:
            if env_backup is not None:
                env_file.write_bytes(env_backup)
            return
        _emit(log, "git pull did not complete cleanly; re-downloading archive...")

    ref = parse_github_url(github_url)
    _download_github_zip(ref, dest_dir, log=log)
    if env_backup is not None:
        env_file.write_bytes(env_backup)


def import_local_folder(
    src_folder: Path,
    dest_dir: Path,
    log: Optional[LogCallback] = None,
) -> None:
    """Import a local bot directory into dest_dir."""
    src = Path(src_folder)
    if not src.exists() or not src.is_dir():
        raise FileNotFoundError(f"Local folder does not exist: {src}")
    _emit(log, f"Copying files from {src}...")
    _copy_tree_contents(src, dest_dir)
    _emit(log, "Local folder imported successfully.")


def import_local_files(
    paths: Iterable[Path],
    dest_dir: Path,
    log: Optional[LogCallback] = None,
) -> None:
    """Import one or more local files (including .zip bundles) into dest_dir."""
    path_list = [Path(p) for p in paths]
    if not path_list:
        raise ValueError("No files were selected.")

    dest_dir.mkdir(parents=True, exist_ok=True)
    for src in path_list:
        if not src.exists():
            raise FileNotFoundError(f"File not found: {src}")
        if src.is_dir():
            _emit(log, f"Copying directory {src.name}...")
            _copy_tree_contents(src, dest_dir / src.name)
        elif src.suffix.lower() == ".zip":
            _emit(log, f"Extracting archive {src.name}...")
            with tempfile.TemporaryDirectory() as tmp_dir:
                extract_dir = Path(tmp_dir)
                _safe_extract_zip(src, extract_dir)
                _unwrap_single_root_dir(extract_dir)
                _copy_tree_contents(extract_dir, dest_dir)
        else:
            _emit(log, f"Copying file {src.name}...")
            shutil.copy2(src, dest_dir / src.name)
    _emit(log, f"Imported {len(path_list)} item(s).")
