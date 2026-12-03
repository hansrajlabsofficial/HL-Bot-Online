"""Tests for first-launch Discord invite auto-open, social URLs, and owner attribution."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hl_bot_online import (
    APP_COPYRIGHT,
    APP_OWNER,
    DISCORD_INVITE_URL,
    GITHUB_ORG_URL,
)
from hl_bot_online.config import AppSettings, ConfigStore
from hl_bot_online.ui.app import HLBotOnlineApp


class FirstLaunchAndLinksTests(unittest.TestCase):
    def test_metadata_constants(self) -> None:
        self.assertEqual(APP_OWNER, "VAGHELA HANSRAJ SINH")
        self.assertEqual(APP_COPYRIGHT, "© 2026 | Developed by HL-Hansraj-Labs | All Rights Reserved.")
        self.assertEqual(GITHUB_ORG_URL, "https://github.com/hansrajlabsofficial")
        self.assertEqual(DISCORD_INVITE_URL, "https://discord.gg/NVFeE5ygF2")

    def test_first_launch_opens_discord_once_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_env = os.environ.get("HL_BOT_ONLINE_DATA_DIR")
            os.environ["HL_BOT_ONLINE_DATA_DIR"] = tmp
            try:
                store = ConfigStore(Path(tmp))
                self.assertFalse(store.load_settings().first_launch_discord_opened)

                with patch("webbrowser.open") as mock_open:
                    app = HLBotOnlineApp(start_minimized=True)
                    app.root.after(550, app.exit_application)
                    app.run()

                mock_open.assert_called_once_with("https://discord.gg/NVFeE5ygF2")
                self.assertTrue(store.load_settings().first_launch_discord_opened)

                # Second launch must NOT auto-open again
                with patch("webbrowser.open") as mock_open_again:
                    app2 = HLBotOnlineApp(start_minimized=True)
                    app2.root.after(550, app2.exit_application)
                    app2.run()

                mock_open_again.assert_not_called()
            finally:
                if old_env is None:
                    os.environ.pop("HL_BOT_ONLINE_DATA_DIR", None)
                else:
                    os.environ["HL_BOT_ONLINE_DATA_DIR"] = old_env


if __name__ == "__main__":
    unittest.main()
