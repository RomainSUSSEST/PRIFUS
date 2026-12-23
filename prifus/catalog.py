import json
from http.client import HTTPException
import os
import re
import struct
import tempfile
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from . import VERSION


RELEASE = "https://api.github.com/repos/dofusdude/dofus3-main/releases/latest"
EXPORTS = "https://github.com/dofusdude/dofus3-main/releases/download"
ICONS = "https://api.dofusdu.de/dofus3/v1/img/item"
ANKAMA_ICONS = "https://static.ankama.com/dofus/www/game/items/200"
ALLOWED_HOSTS = frozenset({
    "api.github.com",
    "github.com",
    "api.dofusdu.de",
    "static.ankama.com",
})


def normalize(text):
    letters = unicodedata.normalize("NFKD", text.casefold().replace("œ", "oe").replace("æ", "ae"))
    letters = "".join(letter for letter in letters if not unicodedata.combining(letter))
    return " ".join(re.findall(r"[a-z0-9]+", letters))


@dataclass(frozen=True)
class Item:
    id: int
    name: str
    level: int | None
    kind: str
    icon: int | None


class Catalog:
    def __init__(self, data):
        self.data = data
        self.version = data["version"]
        self.items = {row[0]: Item(*row) for row in data["items"]}
        self.recipes = {
            entry[0]: (entry[1], tuple((row[0], row[1]) for row in entry[2]))
            for entry in data["recipes"]
        }
        self.ingredients = {ingredient for _, parts in self.recipes.values() for ingredient, _ in parts}
        self.craft_scope = frozenset(self.recipes) | self.ingredients
        self.names = defaultdict(list)
        self.search_names = {}
        for item in self.items.values():
            self.search_names[item.id] = normalize(item.name)
            if item.name:
                self.names[self.search_names[item.id]].append(item)
        self.alphabetical = sorted(
            self.craft_scope,
            key=lambda identifier: (self.search_names[identifier], identifier),
        )

    def search(self, query):
        words = normalize(query).split()
        if not words:
            return self.alphabetical
        return [
            identifier for identifier in self.alphabetical
            if all(word in self.search_names[identifier] for word in words)
        ]

    def identify(self, name, level=None, kind=""):
        candidates = self.names.get(normalize(name), ())
        if level is not None:
            candidates = [item for item in candidates if item.level == level]
        if len(candidates) > 1 and kind:
            suffix = normalize(kind)
            candidates = [
                item for item in candidates
                if item.kind and re.search(rf"\b{re.escape(normalize(item.kind))}\b", suffix)
            ]
        return candidates[0] if len(candidates) == 1 else None


def ensure_allowed_url(url):
    host = urlparse(url).hostname
    if host not in ALLOWED_HOSTS:
        raise ValueError(f"Hôte distant non autorisé : {host or url}")


def download(url, limit):
    ensure_allowed_url(url)
    request = Request(url, headers={"User-Agent": f"DofusPrix/{VERSION}"})
    with urlopen(request, timeout=20) as response:
        host = urlparse(response.geturl()).hostname
        if host not in ALLOWED_HOSTS:
            raise ValueError(f"Redirection vers un hôte non autorisé : {host or response.geturl()}")
        body = response.read(limit + 1)
    if len(body) > limit:
        raise ValueError("Le fichier distant dépasse la taille prévue.")
    return body


def valid_png(data):
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return False
    offset = 8
    seen_ihdr = False
    seen_idat = False
    while offset + 8 <= len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        chunk_type = data[offset + 4:offset + 8]
        offset += 8
        if offset + length + 4 > len(data):
            return False
        if chunk_type == b"IHDR":
            seen_ihdr = length == 13
        elif chunk_type == b"IDAT":
            seen_idat = True
        elif chunk_type == b"IEND":
            return seen_ihdr and seen_idat and length == 0
        offset += length + 4
    return False


def read_json(url, maximum=65_000_000):
    return json.loads(download(url, maximum))


def write_atomic(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
    try:
        temporary.write_bytes(payload)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def load_catalog(path):
    if not path.exists():
        return None
    return Catalog(json.loads(path.read_bytes()))


def build_catalog(version, mapped_items, raw_recipes):
    items = {}
    for row in mapped_items:
        identifier = row["ankama_id"]
        icon = re.search(r"/([0-9]+)\.png$", row.get("image", ""))
        items[identifier] = [
            identifier, row["name"].get("fr", ""), row.get("level"),
            row["type"]["name"].get("fr", ""), int(icon[1]) if icon else None,
        ]
    recipes = {}
    for reference in raw_recipes["references"]["RefIds"]:
        if "data" not in reference:
            continue
        row = reference["data"]
        ingredients = list(zip(row["ingredientIds"]["Array"], row["quantities"]["Array"], strict=True))
        if not ingredients or any(quantity < 1 for _, quantity in ingredients):
            raise ValueError(f"Quantités invalides dans la recette {row['resultId']}.")
        identifier = row["resultId"]
        if identifier in recipes:
            raise ValueError(f"Recette en double dans le catalogue ({identifier}).")
        recipes[identifier] = [identifier, row.get("resultQuantity", 1), ingredients]
    expected = raw_recipes["objectsById"]["m_keys"]["Array"]
    if not items or not recipes or set(recipes) != set(expected):
        raise ValueError("L’export ne contient pas toutes les recettes annoncées.")
    # Keep every recipe, including references lacking a localized name in the item export.
    for identifier, _, ingredients in recipes.values():
        items.setdefault(identifier, [identifier, "", None, "", None])
        for ingredient, _ in ingredients:
            items.setdefault(ingredient, [ingredient, "", None, "", None])
    return Catalog({"version": version, "items": list(items.values()), "recipes": list(recipes.values())})


def refresh_catalog(path, current_version=None):
    version = read_json(RELEASE, 2_000_000)["tag_name"]
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", version):
        raise ValueError("Version de catalogue inconnue.")
    if version == current_version:
        return None
    mapped_items = read_json(f"{EXPORTS}/{version}/MAPPED_ITEMS.json")
    raw_recipes = read_json(f"{EXPORTS}/{version}/recipes.json", 10_000_000)
    catalog = build_catalog(version, mapped_items, raw_recipes)
    write_atomic(path, json.dumps(catalog.data, ensure_ascii=False, separators=(",", ":")).encode())
    return catalog


def fetch_icon(directory, icon, *, cache_only=False, refresh=False):
    path = directory / f"{icon}.png"

    if not refresh and path.is_file():
        image = path.read_bytes()
        if valid_png(image):
            return image
    if cache_only:
        return None
    for url in (f"{ICONS}/{icon}-64.png", f"{ANKAMA_ICONS}/{icon}.png"):
        try:
            image = download(url, 512_000)
        except (OSError, ValueError, HTTPException):
            continue
        if valid_png(image):
            write_atomic(path, image)
            return image
    raise ValueError(f"PNG invalide ou indisponible : {icon}")
