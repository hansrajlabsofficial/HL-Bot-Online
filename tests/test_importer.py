"""Tests for GitHub URL parsing and local file/archive importing."""

from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path

from hl_bot_online.importer import (
    import_local_files,
    import_local_folder,
    parse_github_url,
)


class ImporterTests(unittest.TestCase):
    def test_parse_github_url_variants(self) -> None:
        ref1 = parse_github_url("https://github.com/hansrajlabsofficial/HL-Bot-Online")
        self.assertEqual(ref1.owner, "hansrajlabsofficial")
        self.assertEqual(ref1.repo, "HL-Bot-Online")
        self.assertIsNone(ref1.branch)

        ref2 = parse_github_url("https://github.com/user/my-bot.git")
        self.assertEqual(ref2.repo, "my-bot")

        ref3 = parse_github_url("https://github.com/user/my-bot/tree/dev")
        self.assertEqual(ref3.branch, "dev")

        ref4 = parse_github_url("user/sample-bot")
        self.assertEqual(ref4.owner, "user")
        self.assertEqual(ref4.repo, "sample-bot")

        with self.assertRaises(ValueError):
            parse_github_url("https://gitlab.com/user/repo")

        with self.assertRaises(ValueError):
            parse_github_url("")

    def test_import_local_folder_skips_ignored_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src_bot"
            (src / "__pycache__").mkdir(parents=True)
            (src / "cogs").mkdir(parents=True)
            (src / "bot.py").write_text("print('hi')\n", encoding="utf-8")
            (src / "__pycache__" / "bot.pyc").write_bytes(b"123")
            (src / "cogs" / "ping.py").write_text("# cog\n", encoding="utf-8")

            dest = root / "dest"
            import_local_folder(src, dest)
            self.assertTrue((dest / "bot.py").exists())
            self.assertTrue((dest / "cogs" / "ping.py").exists())
            self.assertFalse((dest / "__pycache__").exists())

    def test_import_local_zip_unwraps_single_root_and_blocks_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good_zip = root / "bot.zip"
            with zipfile.ZipFile(good_zip, "w") as zf:
                zf.writestr("my-bot-main/bot.py", "print('hello')\n")
                zf.writestr("my-bot-main/requirements.txt", "discord.py\n")

            dest = root / "dest_good"
            import_local_files([good_zip], dest)
            self.assertTrue((dest / "bot.py").exists())
            self.assertTrue((dest / "requirements.txt").exists())

            bad_zip = root / "evil.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("../../outside.txt", "evil")

            with self.assertRaises(ValueError):
                import_local_files([bad_zip], root / "dest_bad")


if __name__ == "__main__":
    unittest.main()
