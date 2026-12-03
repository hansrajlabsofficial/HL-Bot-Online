"""GitHub Releases version checking and update downloader."""

from __future__ import annotations

import json
import re
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from hl_bot_online import (
    APP_VERSION,
    GITHUB_API_LATEST_RELEASE_URL,
    GITHUB_OWNER,
    GITHUB_RELEASES_URL,
    GITHUB_REPO,
)


@dataclass
class ReleaseAsset:
    """Downloadable asset attached to a GitHub release."""

    name: str
    download_url: str
    size: int = 0


@dataclass
class UpdateCheckResult:
    """Outcome of checking GitHub Releases for a newer version."""

    status: str  # "update_available" | "up_to_date" | "no_releases" | "error"
    current_version: str
    latest_version: Optional[str] = None
    release_name: Optional[str] = None
    release_notes: str = ""
    html_url: str = GITHUB_RELEASES_URL
    published_at: Optional[str] = None
    assets: List[ReleaseAsset] = field(default_factory=list)
    message: str = ""


def parse_semver(version_str: str) -> Tuple[int, ...]:
    """Parse a version tag like 'v1.2.3-beta.1' into comparable integer tuple."""
    cleaned = version_str.strip().lstrip("vV")
    core = cleaned.split("-", 1)[0].split("+", 1)[0]
    nums = [int(p) for p in re.findall(r"\d+", core)]
    return tuple(nums) if nums else (0,)


def is_newer_version(latest: str, current: str) -> bool:
    """Return True if latest > current using numeric version components."""
    a = list(parse_semver(latest))
    b = list(parse_semver(current))
    length = max(len(a), len(b))
    a.extend([0] * (length - len(a)))
    b.extend([0] * (length - len(b)))
    return tuple(a) > tuple(b)


def check_for_updates(
    current_version: str = APP_VERSION,
    owner: str = GITHUB_OWNER,
    repo: str = GITHUB_REPO,
    timeout: int = 12,
) -> UpdateCheckResult:
    """Check GitHub Releases API for the latest published release."""
    api_url = (
        GITHUB_API_LATEST_RELEASE_URL
        if owner == GITHUB_OWNER and repo == GITHUB_REPO
        else f"https://api.github.com/repos/{owner}/{repo}/releases/latest"
    )
    releases_page = f"https://github.com/{owner}/{repo}/releases"

    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"HL-Bot-Online/{current_version}",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            # Either no published releases yet or repo not public
            return UpdateCheckResult(
                status="no_releases",
                current_version=current_version,
                html_url=releases_page,
                message="No published releases found on GitHub yet.",
            )
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            html_url=releases_page,
            message=f"GitHub API returned HTTP {exc.code}.",
        )
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            html_url=releases_page,
            message=f"Could not reach GitHub: {exc}",
        )
    except json.JSONDecodeError as exc:
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            html_url=releases_page,
            message=f"Invalid response from GitHub: {exc}",
        )

    tag = str(payload.get("tag_name") or "").strip()
    if not tag:
        return UpdateCheckResult(
            status="no_releases",
            current_version=current_version,
            html_url=releases_page,
            message="Latest release metadata did not include a version tag.",
        )

    assets: List[ReleaseAsset] = []
    for raw_asset in payload.get("assets") or []:
        if isinstance(raw_asset, dict) and raw_asset.get("browser_download_url"):
            assets.append(
                ReleaseAsset(
                    name=str(raw_asset.get("name", "release-asset")),
                    download_url=str(raw_asset["browser_download_url"]),
                    size=int(raw_asset.get("size") or 0),
                )
            )

    html_url = str(payload.get("html_url") or releases_page)
    notes = str(payload.get("body") or "").strip()
    rel_name = str(payload.get("name") or tag)
    published_at = payload.get("published_at")

    if is_newer_version(tag, current_version):
        return UpdateCheckResult(
            status="update_available",
            current_version=current_version,
            latest_version=tag,
            release_name=rel_name,
            release_notes=notes,
            html_url=html_url,
            published_at=published_at,
            assets=assets,
            message=f"A new version ({tag}) is available!",
        )

    return UpdateCheckResult(
        status="up_to_date",
        current_version=current_version,
        latest_version=tag,
        release_name=rel_name,
        release_notes=notes,
        html_url=html_url,
        published_at=published_at,
        assets=assets,
        message=f"You are running the latest version ({current_version}).",
    )


def select_preferred_asset(assets: List[ReleaseAsset]) -> Optional[ReleaseAsset]:
    """Pick the best Windows installer/archive asset if available."""
    for ext in (".exe", ".msi", ".zip"):
        for asset in assets:
            if asset.name.lower().endswith(ext):
                return asset
    return assets[0] if assets else None


def download_release_asset(
    asset: ReleaseAsset,
    dest_dir: Optional[Path] = None,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> Path:
    """Download a release asset into dest_dir (defaults to system temp)."""
    target_dir = Path(dest_dir) if dest_dir else Path(tempfile.gettempdir()) / "HL-Bot-Online-Updates"
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / Path(asset.name).name

    req = urllib.request.Request(
        asset.download_url,
        headers={"User-Agent": f"HL-Bot-Online/{APP_VERSION}"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp, target_file.open("wb") as out:
        total = int(resp.headers.get("Content-Length") or asset.size or 0)
        downloaded = 0
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            out.write(chunk)
            downloaded += len(chunk)
            if on_progress:
                on_progress(downloaded, total)

    if not target_file.exists() or target_file.stat().st_size == 0:
        raise RuntimeError("Downloaded update file was empty.")
    return target_file
