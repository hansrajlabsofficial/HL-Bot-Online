"""Tests for GitHub Releases version checking."""

from __future__ import annotations

import io
import json
import unittest
import urllib.error
from unittest.mock import patch

from hl_bot_online.updater import (
    ReleaseAsset,
    check_for_updates,
    is_newer_version,
    select_preferred_asset,
)


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._data = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class UpdaterTests(unittest.TestCase):
    def test_semver_comparison(self) -> None:
        self.assertTrue(is_newer_version("v1.2.0", "1.0.0"))
        self.assertTrue(is_newer_version("1.0.1", "1.0.0"))
        self.assertFalse(is_newer_version("v1.0.0", "1.0.0"))
        self.assertFalse(is_newer_version("0.9.9", "1.0.0"))

    def test_check_for_updates_available(self) -> None:
        payload = {
            "tag_name": "v2.1.0",
            "name": "HL Bot Online v2.1.0",
            "body": "Bug fixes and tray improvements",
            "html_url": "https://github.com/hansrajlabsofficial/HL-Bot-Online/releases/tag/v2.1.0",
            "assets": [
                {
                    "name": "HL-Bot-Online-Setup.exe",
                    "browser_download_url": "https://example.com/setup.exe",
                    "size": 1024,
                }
            ],
        }
        with patch("urllib.request.urlopen", return_value=_FakeResponse(payload)):
            res = check_for_updates(current_version="1.0.0")
        self.assertEqual(res.status, "update_available")
        self.assertEqual(res.latest_version, "v2.1.0")
        self.assertEqual(len(res.assets), 1)
        self.assertEqual(select_preferred_asset(res.assets), res.assets[0])

    def test_check_for_updates_no_releases_404(self) -> None:
        err = urllib.error.HTTPError(
            url="https://api.github.com/repos/hansrajlabsofficial/HL-Bot-Online/releases/latest",
            code=404,
            msg="Not Found",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b""),
        )
        with patch("urllib.request.urlopen", side_effect=err):
            res = check_for_updates(current_version="1.0.0")
        self.assertEqual(res.status, "no_releases")

    def test_select_preferred_asset_order(self) -> None:
        assets = [
            ReleaseAsset(name="source.tar.gz", download_url="https://example.com/a"),
            ReleaseAsset(name="app.zip", download_url="https://example.com/b"),
            ReleaseAsset(name="installer.exe", download_url="https://example.com/c"),
        ]
        chosen = select_preferred_asset(assets)
        assert chosen is not None
        self.assertEqual(chosen.name, "installer.exe")


if __name__ == "__main__":
    unittest.main()
