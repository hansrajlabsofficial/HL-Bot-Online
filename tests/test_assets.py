"""Tests for bundled application icon assets."""

from __future__ import annotations

import unittest

from hl_bot_online.tray import ensure_app_icon_file, ensure_app_png_file


class AssetsTests(unittest.TestCase):
    def test_bundled_app_icons_exist(self) -> None:
        ico = ensure_app_icon_file()
        png = ensure_app_png_file()
        self.assertTrue(ico.exists())
        self.assertEqual(ico.suffix.lower(), ".ico")
        self.assertGreater(ico.stat().st_size, 1024)
        self.assertIsNotNone(png)
        assert png is not None
        self.assertTrue(png.exists())
        self.assertEqual(png.suffix.lower(), ".png")


if __name__ == "__main__":
    unittest.main()
