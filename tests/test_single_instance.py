"""Tests for SingleInstanceGuard preventing two simultaneous app instances."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from hl_bot_online.single_instance import SingleInstanceGuard


class SingleInstanceTests(unittest.TestCase):
    def test_second_instance_blocked_and_triggers_activate_callback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            activated = threading.Event()

            guard1 = SingleInstanceGuard(data_dir=data_dir)
            guard1.set_activate_callback(activated.set)
            try:
                self.assertTrue(guard1.try_acquire())

                guard2 = SingleInstanceGuard(data_dir=data_dir)
                self.assertFalse(guard2.try_acquire(notify_existing=True))
                self.assertTrue(activated.wait(timeout=3.0))
            finally:
                guard1.release()

            # After release, a new instance can acquire cleanly
            guard3 = SingleInstanceGuard(data_dir=data_dir)
            try:
                self.assertTrue(guard3.try_acquire())
            finally:
                guard3.release()

    def test_second_process_exits_immediately_and_wakes_first(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            activated = threading.Event()
            guard1 = SingleInstanceGuard(data_dir=data_dir, on_activate=activated.set)
            self.assertTrue(guard1.try_acquire())
            try:
                env = os.environ.copy()
                env["HL_BOT_ONLINE_DATA_DIR"] = str(data_dir)
                proc = subprocess.run(
                    [sys.executable, "main.py"],
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=5,
                )
                self.assertEqual(proc.returncode, 0)
                self.assertTrue(activated.wait(timeout=3.0))
            finally:
                guard1.release()


if __name__ == "__main__":
    unittest.main()
