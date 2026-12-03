"""Tests for entrypoint and settings/.env auto-detection."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from hl_bot_online.settings_detector import (
    apply_bot_settings,
    detect_bot_settings,
    detect_entrypoints,
    parse_env_file,
)


class SettingsDetectorTests(unittest.TestCase):
    def test_detect_entrypoint_prefers_bot_script(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            (proj / "utils.py").write_text("def helper(): pass\n", encoding="utf-8")
            (proj / "bot.py").write_text(
                'import discord\nfrom discord.ext import commands\nbot = commands.Bot(command_prefix="!")\nbot.run("x")\n',
                encoding="utf-8",
            )
            best, candidates = detect_entrypoints(proj)
            self.assertEqual(best, "bot.py")
            self.assertIn("utils.py", candidates)

    def test_detect_bot_settings_merges_templates_code_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            (proj / ".env.example").write_text("DISCORD_TOKEN=replace_me\nPREFIX=!\n", encoding="utf-8")
            (proj / "bot.py").write_text(
                'import os\nGUILD_ID = os.getenv("GUILD_ID", "123")\nOWNER = os.environ["OWNER_ID"]\n',
                encoding="utf-8",
            )
            (proj / "config.json").write_text(json.dumps({"token": "old", "prefix": "?"}), encoding="utf-8")

            detected = detect_bot_settings(proj)
            self.assertEqual(detected["DISCORD_TOKEN"], "replace_me")
            self.assertEqual(detected["PREFIX"], "!")
            self.assertEqual(detected["GUILD_ID"], "123")
            self.assertEqual(detected["OWNER_ID"], "")

            apply_bot_settings(proj, {"DISCORD_TOKEN": "new secret token", "PREFIX": "$"})
            parsed = parse_env_file(proj / ".env")
            self.assertEqual(parsed["DISCORD_TOKEN"], "new secret token")
            self.assertEqual(parsed["PREFIX"], "$")

            updated_json = json.loads((proj / "config.json").read_text(encoding="utf-8"))
            self.assertEqual(updated_json["token"], "new secret token")
            self.assertEqual(updated_json["prefix"], "$")


if __name__ == "__main__":
    unittest.main()
