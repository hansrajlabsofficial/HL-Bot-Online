"""Tests for built-in wallpapers, background upload, and background URL download."""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from hl_bot_online.backgrounds import (
    BUILTIN_BACKGROUNDS,
    download_background_url,
    list_saved_custom_backgrounds,
    resolve_background_path,
    upload_background_file,
)


def _make_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 36), (20, 30, 60)).save(buf, format="PNG")
    return buf.getvalue()


class _FakeImageResp:
    def __init__(self, data: bytes) -> None:
        self._stream = io.BytesIO(data)

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class BackgroundsTests(unittest.TestCase):
    def test_builtin_wallpapers_exist_and_resolve(self) -> None:
        self.assertIsNone(resolve_background_path(""))
        non_empty = [spec for spec, _ in BUILTIN_BACKGROUNDS if spec]
        self.assertEqual(len(non_empty), 4)
        for spec in non_empty:
            p = resolve_background_path(spec)
            self.assertIsNotNone(p, f"Missing built-in background: {spec}")
            assert p is not None
            self.assertTrue(p.exists())

    def test_upload_background_file_validates_and_persists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "appdata"
            src_img = root / "my_wall.png"
            src_img.write_bytes(_make_png_bytes())

            saved = upload_background_file(src_img, data_dir=data_dir)
            self.assertTrue(saved.exists())
            self.assertEqual(saved.parent, data_dir / "backgrounds")
            self.assertIn(saved, list_saved_custom_backgrounds(data_dir=data_dir))

            bad_file = root / "not_an_image.txt"
            bad_file.write_text("hello", encoding="utf-8")
            with self.assertRaises(ValueError):
                upload_background_file(bad_file, data_dir=data_dir)

    def test_download_background_url_validates_scheme_and_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / "appdata"
            with self.assertRaises(ValueError):
                download_background_url("ftp://example.com/bg.png", data_dir=data_dir)

            png_bytes = _make_png_bytes()
            with patch("urllib.request.urlopen", return_value=_FakeImageResp(png_bytes)):
                saved = download_background_url("https://example.com/wallpapers/cool_bg.png", data_dir=data_dir)
            self.assertTrue(saved.exists())
            self.assertEqual(saved.suffix, ".png")

            with patch("urllib.request.urlopen", return_value=_FakeImageResp(b"not-an-image")):
                with self.assertRaises(ValueError):
                    download_background_url("https://example.com/bad.html", data_dir=data_dir)


if __name__ == "__main__":
    unittest.main()
