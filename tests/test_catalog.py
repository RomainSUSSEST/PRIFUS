import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path

from prifus.assets import ASSETS
from prifus.catalog import ensure_allowed_url, fetch_icon, valid_png


class CatalogSecurityTest(unittest.TestCase):
    def test_allowed_hosts_accept_official_urls(self):
        ensure_allowed_url("https://api.github.com/repos/dofusdude/dofus3-main/releases/latest")
        ensure_allowed_url("https://github.com/dofusdude/dofus3-main/releases/download/1.0.0.0/recipes.json")

    def test_unknown_host_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "non autorisé"):
            ensure_allowed_url("https://evil.example/data.json")

    def test_valid_png_accepts_real_icon(self):
        self.assertTrue(valid_png((ASSETS / "icons" / "prifus.png").read_bytes()))

    def test_valid_png_rejects_truncated_file(self):
        image = (ASSETS / "icons" / "prifus.png").read_bytes()
        self.assertFalse(valid_png(image[:32]))

    def test_fetch_icon_rejects_invalid_download(self):
        image = (ASSETS / "icons" / "prifus.png").read_bytes()
        with TemporaryDirectory() as folder, patch("prifus.catalog.download") as download:
            directory = Path(folder)
            download.return_value = b"\x89PNG\r\n\x1a\n" + b"x" * 40
            with self.assertRaisesRegex(ValueError, "indisponible"):
                fetch_icon(directory, 99)
            download.side_effect = None
            download.return_value = image
            self.assertEqual(fetch_icon(directory, 99), image)