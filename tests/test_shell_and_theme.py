"""Tests for interactive bot shell runner and background theme/animation helpers."""

from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path

from hl_bot_online.config import AppSettings, BotProfile, ConfigStore
from hl_bot_online.shell_runner import BotShellRunner
from hl_bot_online.ui.theme import BACKGROUND_PRESETS, COLORS, interpolate_hex, set_theme


class ShellAndThemeTests(unittest.TestCase):
    def test_shell_runner_executes_command_in_bot_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root / "source"
            venv_dir = root / ".venv"
            workspace.mkdir()
            (workspace / "hello.txt").write_text("ok", encoding="utf-8")

            profile = BotProfile(
                id="shell-bot-1",
                name="Shell Bot",
                source_type="local",
                source_location=str(workspace),
                workspace_dir=str(workspace),
                venv_dir=str(venv_dir),
                env_vars={"MY_SHELL_VAR": "abc123"},
            )

            lines: list[str] = []
            done_event = threading.Event()
            rc_holder: list[int] = []

            def on_out(_bid: str, line: str) -> None:
                lines.append(line)

            def on_done(_bid: str, rc: int) -> None:
                rc_holder.append(rc)
                done_event.set()

            runner = BotShellRunner(on_output=on_out, on_done=on_done)
            runner.run_command(profile, "python -c \"import os; print('VAR=' + os.environ.get('MY_SHELL_VAR', ''))\"")
            self.assertTrue(done_event.wait(timeout=5.0))
            self.assertEqual(rc_holder, [0])
            self.assertTrue(any("VAR=abc123" in ln for ln in lines), f"Lines: {lines}")

    def test_theme_presets_and_color_interpolation(self) -> None:
        try:
            self.assertIn("obsidian", BACKGROUND_PRESETS)
            self.assertEqual(set_theme("cyber_emerald", animations_enabled=False), "cyber_emerald")
            self.assertEqual(COLORS["bg_root"], BACKGROUND_PRESETS["cyber_emerald"]["bg_root"])
            self.assertEqual(interpolate_hex("#000000", "#ffffff", 0.5), "#7f7f7f")
        finally:
            set_theme("obsidian", animations_enabled=True)

    def test_settings_persistence_for_background_options(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(Path(tmp))
            settings = AppSettings(
                background_theme="midnight_purple",
                custom_background_path="C:/wallpapers/bot.png",
                enable_animations=False,
            )
            store.save_settings(settings)
            loaded = store.load_settings()
            self.assertEqual(loaded.background_theme, "midnight_purple")
            self.assertEqual(loaded.custom_background_path, "C:/wallpapers/bot.png")
            self.assertFalse(loaded.enable_animations)


if __name__ == "__main__":
    unittest.main()
