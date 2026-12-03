"""Tests for Streamer Mode capture protection, secret/path masking, and UI toggle."""

from __future__ import annotations

import os
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from hl_bot_online.config import BotProfile
from hl_bot_online.streamer_mode import (
    mask_local_path,
    redact_sensitive_text,
    set_window_capture_protection,
)
from hl_bot_online.ui.app import HLBotOnlineApp


class StreamerModeTests(unittest.TestCase):
    def test_redact_sensitive_text_masks_tokens_webhooks_paths_and_secrets(self) -> None:
        fake_token = ".".join(["A" * 24, "B" * 6, "C" * 28])
        fake_webhook = "https://ptb.discord.com/api/webhooks/0000000000/" + ("x" * 24)
        raw = (
            f"Token={fake_token} Webhook={fake_webhook} "
            r"Path=C:\Users\Alice\AppData\Local\Bot\bot.py Custom=my-super-secret"
        )

        self.assertEqual(redact_sensitive_text(raw, False), raw)

        masked = redact_sensitive_text(raw, True, extra_secrets=["my-super-secret"])
        self.assertNotIn(fake_token, masked)
        self.assertNotIn(fake_webhook, masked)
        self.assertNotIn("Alice", masked)
        self.assertNotIn("my-super-secret", masked)
        self.assertIn("***", masked)

        self.assertEqual(mask_local_path(r"D:\Bots\MusicBot", True), "***")
        self.assertEqual(mask_local_path("https://github.com/user/bot", True), "https://github.com/user/bot")

    @unittest.skipUnless(sys.platform == "win32", "Windows-only capture protection test")
    def test_window_capture_protection_toggles_cleanly(self) -> None:
        root = tk.Tk()
        try:
            self.assertTrue(set_window_capture_protection(root, True))
            self.assertTrue(set_window_capture_protection(root, False))
        finally:
            root.destroy()

    def test_ui_streamer_mode_toggle_masks_env_console_and_shell(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_env = os.environ.get("HL_BOT_ONLINE_DATA_DIR")
            os.environ["HL_BOT_ONLINE_DATA_DIR"] = tmp
            try:
                ws = Path(tmp) / "bots" / "demo" / "source"
                ws.mkdir(parents=True)
                (ws / "bot.py").write_text("print('ok')\n", encoding="utf-8")
                prof = BotProfile(
                    id="demo-1",
                    name="Demo Bot",
                    source_type="local",
                    source_location=str(ws),
                    workspace_dir=str(ws),
                    venv_dir=str(ws.parent / ".venv"),
                    entrypoint="bot.py",
                    dependencies_installed=True,
                    env_vars={"DISCORD_TOKEN": "super-secret-value-99", "PREFIX": "!"},
                )

                with patch("webbrowser.open"):
                    app = HLBotOnlineApp(start_minimized=True)
                    app.store.upsert_bot(prof)
                    app.bots = app.store.load_bots()
                    app._select_bot("demo-1")

                    self.assertFalse(app.settings.streamer_mode)
                    self.assertEqual(app.streamer_btn.cget("text"), "Streamer: OFF")

                    app.toggle_streamer_mode()
                    self.assertTrue(app.settings.streamer_mode)
                    self.assertTrue(app.store.load_settings().streamer_mode)
                    self.assertEqual(app.streamer_btn.cget("text"), "Streamer: ON")

                    # All .env rows must be masked and locked in Streamer Mode
                    for row in app.env_rows:
                        self.assertEqual(row.val_entry.cget("show"), "*")
                        self.assertEqual(str(row.toggle_btn.cget("state")), "disabled")

                    # Console and Shell output must mask secrets & paths with ***
                    app._append_log_line("demo-1", r"Loaded super-secret-value-99 from C:\Users\Alice\bot.py")
                    console_out = app.console_text.get("1.0", "end")
                    self.assertNotIn("super-secret-value-99", console_out)
                    self.assertNotIn("Alice", console_out)
                    self.assertIn("***", console_out)

                    app._append_shell_line("demo-1", r"$ cd C:\Users\Alice\Bot && echo super-secret-value-99")
                    shell_out = app.shell_text.get("1.0", "end")
                    self.assertNotIn("super-secret-value-99", shell_out)
                    self.assertNotIn("Alice", shell_out)
                    self.assertIn("***", shell_out)

                    app.exit_application()
            finally:
                if old_env is None:
                    os.environ.pop("HL_BOT_ONLINE_DATA_DIR", None)
                else:
                    os.environ["HL_BOT_ONLINE_DATA_DIR"] = old_env


if __name__ == "__main__":
    unittest.main()
