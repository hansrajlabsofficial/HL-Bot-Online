"""Tests for dependency scanning and plan generation."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hl_bot_online.dependencies import (
    _pip_install_with_binary_preference,
    detect_dependencies,
    scan_python_imports,
)


class DependencyTests(unittest.TestCase):
    def test_detect_from_requirements_txt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            (proj / "requirements.txt").write_text(
                "# comment\ndiscord.py>=2.3.0\npython-dotenv==1.0.1 # inline\n",
                encoding="utf-8",
            )
            plan = detect_dependencies(proj)
            self.assertEqual(plan.runtime, "python")
            self.assertEqual(plan.source, "requirements.txt")
            self.assertEqual(plan.packages, ["discord.py>=2.3.0", "python-dotenv==1.0.1"])

    def test_detect_from_pyproject(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            (proj / "pyproject.toml").write_text(
                '[project]\nname = "bot"\ndependencies = ["discord.py", "aiohttp>=3.9"]\n',
                encoding="utf-8",
            )
            plan = detect_dependencies(proj)
            self.assertEqual(plan.source, "pyproject.toml")
            self.assertEqual(plan.packages, ["discord.py", "aiohttp>=3.9"])

    def test_ast_import_scanner_filters_stdlib_and_local_modules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            (proj / "helpers.py").write_text("VALUE = 1\n", encoding="utf-8")
            (proj / "bot.py").write_text(
                "import os\nimport json\nimport discord\nfrom dotenv import load_dotenv\n"
                "from PIL import Image\nimport helpers\n",
                encoding="utf-8",
            )
            pkgs = scan_python_imports(proj)
            self.assertIn("discord.py", pkgs)
            self.assertIn("python-dotenv", pkgs)
            self.assertIn("Pillow", pkgs)
            self.assertNotIn("os", pkgs)
            self.assertNotIn("json", pkgs)
            self.assertNotIn("helpers", pkgs)

    def test_detect_node_package_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            (proj / "package.json").write_text('{"name": "js-bot", "main": "index.js"}', encoding="utf-8")
            plan = detect_dependencies(proj)
            self.assertEqual(plan.runtime, "node")
            self.assertEqual(plan.source, "package.json")

    def test_pip_install_retries_with_only_binary_on_build_error(self) -> None:
        calls = []

        def fake_run(cmd, cwd, log=None):
            calls.append(cmd)
            if "--prefer-binary" in cmd:
                return 1, "ERROR: Failed building wheel for davey\nerror: linker `link.exe` not found"
            return 0, "Successfully installed davey-0.1.7"

        with patch("hl_bot_online.dependencies._run_streaming", side_effect=fake_run):
            _pip_install_with_binary_preference(Path("python.exe"), ["-r", "requirements.txt"], Path("."))

        self.assertEqual(len(calls), 2)
        self.assertIn("--prefer-binary", calls[0])
        self.assertIn("--only-binary=:all:", calls[1])


if __name__ == "__main__":
    unittest.main()
