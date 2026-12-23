import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path

from prifus.assets import ASSETS
from prifus.catalog import ensure_allowed_url, fetch_icon, refresh_catalog, valid_png, load_catalog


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


class CatalogRefreshTest(unittest.TestCase):
    def test_refresh_catalog_initializes_missing_local_file(self):
        version = "1.0.0.0"
        mapped_items = [{
            "ankama_id": 1,
            "name": {"fr": "Anneau"},
            "level": 200,
            "type": {"name": {"fr": "Anneau"}},
            "image": "https://static.ankama.com/dofus/www/game/items/200/99.png",
        }, {
            "ankama_id": 2,
            "name": {"fr": "Bois"},
            "level": 1,
            "type": {"name": {"fr": "Bois"}},
            "image": "https://static.ankama.com/dofus/www/game/items/200/98.png",
        }]
        raw_recipes = {
            "objectsById": {"m_keys": {"Array": [1]}},
            "references": {"RefIds": [{"data": {
                "resultId": 1,
                "resultQuantity": 1,
                "ingredientIds": {"Array": [2]},
                "quantities": {"Array": [8]},
            }}]},
        }

        def fake_read_json(url, maximum=65_000_000):
            if url.endswith("/releases/latest") or "releases/latest" in url:
                return {"tag_name": version}
            if url.endswith("MAPPED_ITEMS.json"):
                return mapped_items
            if url.endswith("recipes.json"):
                return raw_recipes
            raise AssertionError(url)

        with TemporaryDirectory() as folder, patch("prifus.catalog.read_json", fake_read_json):
            path = Path(folder) / "catalogue.json"
            self.assertIsNone(load_catalog(path))
            catalog = refresh_catalog(path)
            self.assertIsNotNone(catalog)
            self.assertTrue(path.is_file())
            reloaded = load_catalog(path)
            self.assertIsNotNone(reloaded)
            self.assertEqual(reloaded.version, version)
            self.assertIn(1, reloaded.recipes)