"""Tests for Windows startup registry integration and complete uninstaller."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from hl_bot_online.startup import is_startup_enabled, set_startup_enabled
from hl_bot_online.uninstaller import perform_uninstall


class StartupAndUninstallTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows-only registry test")
    def test_startup_toggle_and_uninstall_cleanup(self) -> None:
        test_value = "HL_Bot_Online_Test_Entry"
        try:
            set_startup_enabled(True, command='"C:\\Python310\\pythonw.exe" "C:\\bot\\main.py" --minimized', value_name=test_value)
            self.assertTrue(is_startup_enabled(value_name=test_value))

            with tempfile.TemporaryDirectory() as tmp:
                fake_data = Path(tmp) / "hl_data"
                fake_data.mkdir(parents=True)
                (fake_data / "settings.json").write_text("{}", encoding="utf-8")

                report = perform_uninstall(
                    data_dir=fake_data,
                    remove_app_files=False,
                    run_value_name=test_value,
                )
                self.assertTrue(report.startup_removed)
                self.assertFalse(is_startup_enabled(value_name=test_value))
                self.assertFalse(fake_data.exists())
                self.assertEqual(report.data_dir_removed, str(fake_data))
        finally:
            set_startup_enabled(False, value_name=test_value)


if __name__ == "__main__":
    unittest.main()
