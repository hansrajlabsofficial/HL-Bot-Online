"""Tests for BotProcessManager process lifecycle and env injection."""

from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path

from hl_bot_online.bot_runner import BotProcessManager
from hl_bot_online.config import BotProfile


class BotRunnerTests(unittest.TestCase):
    def test_start_stream_logs_and_stop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workspace = root / "source"
            venv_dir = root / ".venv"
            workspace.mkdir()
            (workspace / "bot.py").write_text(
                "import os, time, sys\n"
                "print('BOT_READY:' + os.environ.get('DISCORD_TOKEN', ''), flush=True)\n"
                "time.sleep(10)\n",
                encoding="utf-8",
            )

            profile = BotProfile(
                id="test-bot-1",
                name="Test Bot",
                source_type="local",
                source_location=str(workspace),
                workspace_dir=str(workspace),
                venv_dir=str(venv_dir),
                entrypoint="bot.py",
                auto_restart=False,
                env_vars={"DISCORD_TOKEN": "secret-token-123"},
            )

            logs: list[str] = []
            ready_event = threading.Event()

            def on_log(_bot_id: str, line: str) -> None:
                logs.append(line)
                if "BOT_READY:secret-token-123" in line:
                    ready_event.set()

            mgr = BotProcessManager(on_log=on_log)
            mgr.start_bot(profile)
            try:
                self.assertTrue(ready_event.wait(timeout=5.0), f"Logs received: {logs}")
                self.assertTrue(mgr.is_running(profile.id))
            finally:
                mgr.stop_bot(profile.id)

            self.assertFalse(mgr.is_running(profile.id))
            self.assertEqual(mgr.get_status(profile.id).state, "stopped")


if __name__ == "__main__":
    unittest.main()
