import json
import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from math import ceil


LOTS = (1, 10, 100, 1000)
MAX_QUANTITY = 100_000
UNKNOWN = "- - -"


def craft_batches(wanted, output):
    return ceil(max(1, wanted) / max(1, output))


def clean_name(value):
    return unicodedata.normalize("NFC", " ".join(value.split()))


def key(value):
    return clean_name(value).casefold().replace("’", "'")


def parse_amount(value):
    value = value.strip()
    if not value:
        return None
    pattern = r"([0-9]+|[0-9]{1,3}(?:[ \u00a0\u202f.,][0-9]{3})+)(?:\s*(?:k|kamas?))?"
    match = re.fullmatch(pattern, value, re.IGNORECASE)
    if not match:
        raise ValueError(f"Montant illisible ou ambigu « {value} ».")
    digits = re.sub(r"[^0-9]", "", match[1])
    if len(digits) > 15 or int(digits) == 0:
        raise ValueError("Le prix doit être compris entre 1 et 999 999 999 999 999 kamas.")
    return int(digits)


def parse_quantity(value):
    quantity = int(value) if re.fullmatch(r"[0-9]{1,6}", value.strip()) else 0
    if not 1 <= quantity <= MAX_QUANTITY:
        raise ValueError(f"La quantité doit être comprise entre 1 et {MAX_QUANTITY:,}.".replace(",", " "))
    return quantity


def format_amount(value):
    if value is None:
        return UNKNOWN
    value = f"{value:,.2f}" if isinstance(value, Decimal) else f"{value:,}"
    if "." in value:
        value = value.rstrip("0").rstrip(".")
    return value.replace(",", "\u202f").replace(".", ",")


def relative_date(value, now=None):
    if not value:
        return "Aucune lecture"
    reading = datetime.fromisoformat(value).astimezone(timezone.utc)
    minutes = max(0, int(((now or datetime.now(timezone.utc)) - reading).total_seconds() // 60))
    hours = minutes // 60
    if hours < 1:
        return f"Il y a {minutes}min"
    if hours < 24:
        return f"Il y a {hours}h"
    return f"Il y a {hours // 24}j"


@dataclass(frozen=True)
class Quote:
    value: int | Decimal | None = None
    market: bool = False
    date: str | None = None
    lots: tuple = ()


def scale_quote(quote, factor):
    if quote.value is None:
        return Quote(date=quote.date)
    return Quote(quote.value * factor, quote.market, quote.date)


def total_quote(quotes):
    quotes = tuple(quotes)
    dates = [quote.date for quote in quotes if quote.date]
    return Quote(
        None if any(quote.value is None for quote in quotes) else sum(quote.value for quote in quotes),
        any(quote.market for quote in quotes) and all(quote.market or quote.value == 0 for quote in quotes),
        max(dates, default=None),
    )


@dataclass(frozen=True)
class Prices:
    average: int | None = None
    average_quantity: int = 1
    average_at: str | None = None
    offers: dict[int, tuple[int, str]] | None = None
    no_offers_at: str | None = None

    def available(self):
        return {size: (price, date) for size, (price, date) in (self.offers or {}).items() if price is not None}

    def bulk_price(self, quantity, quote):
        if not quote.market:
            return Quote()
        purchased = sum(size * count for size, count in quote.lots)
        candidates = [
            (Decimal(price) * quantity / size, date)
            for size, (price, date) in self.available().items()
            if ((quantity + size - 1) // size) * size > purchased
        ]
        if not candidates:
            return Quote()
        best = min(value for value, _ in candidates)
        rounded = ceil(best)
        if rounded >= quote.value:
            return Quote()
        return Quote(rounded, date=max(date for value, date in candidates if value == best))

    def estimated(self, quantity):
        if self.average is not None:
            return Decimal(self.average) * quantity / self.average_quantity
        return None

    def buy(self, quantity):
        return purchase({size: price for size, (price, _) in self.available().items()}, quantity)

    def quote(self, quantity, *, best=False):
        if quantity == 0:
            return Quote(0)
        offers = self.available()
        if offers and best:
            # Resell unused units at the same unit price, before any fees.
            cost, date = min((Decimal(price) * quantity / size, date)
                             for size, (price, date) in offers.items())
            return Quote(ceil(cost), True, date)
        if offers:
            lots = purchase_lots({size: price for size, (price, _) in offers.items()}, quantity)
            return Quote(
                sum(offers[size][0] * count for size, count in lots), True,
                max(offers[size][1] for size, _ in lots), lots,
            )
        return Quote(self.estimated(quantity), date=self.average_at)


@dataclass(frozen=True)
class Recipe:
    quantity: int
    ingredients: tuple


def purchase(offers, quantity):
    if not offers:
        return None
    lots = purchase_lots(offers, quantity)
    return sum(offers[size] * count for size, count in lots), sum(size * count for size, count in lots)


def purchase_lots(offers, quantity):
    """Minimize quantity bought, then price, for the divisible HDV lot sizes."""
    smallest = min(offers)
    remaining = ((quantity + smallest - 1) // smallest) * smallest
    economical = []
    for size, price in sorted(offers.items()):
        # Every larger lot can be replaced exactly by lots of the best smaller size.
        if not economical or price <= offers[economical[-1]] * (size // economical[-1]):
            economical.append(size)
    lots = []
    for size in reversed(economical):
        count, remaining = divmod(remaining, size)
        if count:
            lots.append((size, count))
    return tuple(lots)


@dataclass(frozen=True)
class CraftCost:
    market: int | None
    estimated: Decimal | None
    missing_market: int
    missing_estimated: int


class ServerHasPrices(ValueError):
    pass


def craft_cost(rows):
    market_total, estimated_total = 0, Decimal(0)
    missing_market, missing_estimated = 0, 0
    for market, estimated in rows:
        if market is None:
            missing_market += 1
        else:
            market_total += market[0]
        if estimated is None:
            missing_estimated += 1
        else:
            estimated_total += estimated
    return CraftCost(
        None if missing_market else market_total, None if missing_estimated else estimated_total,
        missing_market, missing_estimated,
    )


def shared_reading_date(dates):
    """Return one date for the largest group spanning at most five minutes."""
    present = sorted((datetime.fromisoformat(value), index) for index, value in enumerate(dates) if value)
    if not present:
        return None, dates
    groups = [
        [entry for entry in present[start:] if entry[0] - first <= timedelta(minutes=5)]
        for start, (first, _) in enumerate(present)
    ]
    group = max(groups, key=lambda entries: (len(entries), entries[-1][0]))
    if len(group) == 1 and len(present) > 1:
        return None, dates
    common = dates[group[-1][1]]
    indices = {index for _, index in group}
    return common, [None if index in indices else value for index, value in enumerate(dates)]


class Store:
    def __init__(self, path):
        if str(path) != ":memory:":
            path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=10)
        self.db.execute("PRAGMA busy_timeout=10000")
        if str(path) != ":memory:":
            self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS items (
                server_key TEXT, item_key TEXT, server TEXT, name TEXT, seen TEXT,
                average INTEGER, average_quantity INTEGER, average_at TEXT,
                offers TEXT, no_offers_at TEXT, PRIMARY KEY (server_key, item_key)
            )
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS recipes (item_key TEXT PRIMARY KEY, recipe TEXT)
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS servers (server_key TEXT PRIMARY KEY, name TEXT)
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS preferences (name TEXT PRIMARY KEY, value TEXT)
        """)
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS favorites (
                server_key TEXT, item_id INTEGER, name TEXT, excluded INTEGER NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY (server_key, item_id)
            )
        """)
        try:
            self.db.execute("ALTER TABLE favorites ADD COLUMN quantity INTEGER NOT NULL DEFAULT 1")
        except sqlite3.OperationalError:
            pass
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS inventory (
                server_key TEXT, item_key TEXT, owned INTEGER NOT NULL, PRIMARY KEY (server_key, item_key)
            )
        """)

    def favorites(self, server):
        return {
            item_id: (name, bool(excluded), quantity)
            for item_id, name, excluded, quantity in self.db.execute(
                "SELECT item_id, name, excluded, quantity FROM favorites WHERE server_key = ? ORDER BY name, item_id",
                (key(server),),
            )
        }

    def set_favorite(self, server, item_id, name, excluded, *, quantity=1):
        with self.db:
            if excluded is None:
                self.db.execute("DELETE FROM favorites WHERE server_key = ? AND item_id = ?", (key(server), item_id))
            else:
                quantity = max(1, int(quantity))
                self.db.execute(
                    "INSERT OR REPLACE INTO favorites VALUES (?, ?, ?, ?, ?)",
                    (key(server), item_id, name, int(excluded), quantity),
                )

    def inventory(self, server):
        return dict(self.db.execute("SELECT item_key, owned FROM inventory WHERE server_key = ?", (key(server),)))

    def set_owned(self, server, item_key, owned):
        with self.db:
            if owned:
                self.db.execute("INSERT OR REPLACE INTO inventory VALUES (?, ?, ?)", (key(server), item_key, owned))
            else:
                self.db.execute("DELETE FROM inventory WHERE server_key = ? AND item_key = ?", (key(server), item_key))

    def close(self):
        self.db.close()

    def window_placement(self):
        row = self.db.execute("SELECT value FROM preferences WHERE name = 'window_placement'").fetchone()
        if row is None:
            return None
        try:
            left, top, right, bottom, maximized = json.loads(row[0])
        except (TypeError, ValueError):
            return None
        if not all(type(value) is int and -(2**31) <= value < 2**31 for value in (left, top, right, bottom)):
            return None
        if right > left and bottom > top and type(maximized) is bool:
            return left, top, right, bottom, maximized
        return None

    def set_window_placement(self, placement):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO preferences VALUES ('window_placement', ?)", (json.dumps(placement),))

    def servers(self):
        return [row[0] for row in self.db.execute(
            """SELECT MAX(name) FROM (
                SELECT server_key, server AS name FROM items
                UNION ALL SELECT server_key, name FROM servers
            ) GROUP BY server_key ORDER BY server_key"""
        )]

    def theme_name(self):
        row = self.db.execute("SELECT value FROM preferences WHERE name = 'theme'").fetchone()
        return row[0] if row else None

    def active_server(self):
        stored = self.db.execute("SELECT value FROM preferences WHERE name = 'server'").fetchone()
        if stored:
            return stored[0]
        servers = self.servers()
        return servers[0] if len(servers) == 1 else ""

    def set_active_server(self, name, *, added=()):
        name = clean_name(name)
        if not name:
            raise ValueError("Saisissez un nom de serveur.")
        self.save_settings(name, added)

    def save_settings(self, name, added, theme=None):
        with self.db:
            if theme is not None:
                self.db.execute("INSERT OR REPLACE INTO preferences VALUES ('theme', ?)", (theme,))
            if not name:
                return
            names = [*added, name]
            self.db.executemany("INSERT OR REPLACE INTO servers VALUES (?, ?)", ((key(server), server) for server in names))
            self.db.execute("INSERT OR REPLACE INTO preferences VALUES ('server', ?)", (name,))

    def delete_server(self, name, *, confirmed=False):
        identifier = key(name)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            has_prices = self.db.execute("""
                SELECT 1 FROM items WHERE server_key = ?
                    AND (average IS NOT NULL OR offers NOT IN ('{}', 'null'))
                UNION ALL SELECT 1 FROM favorites WHERE server_key = ?
                UNION ALL SELECT 1 FROM inventory WHERE server_key = ?
                LIMIT 1
            """, (identifier,) * 3).fetchone()
            if has_prices and not confirmed:
                raise ServerHasPrices(name)
            self.db.execute("DELETE FROM items WHERE server_key = ?", (identifier,))
            self.db.execute("DELETE FROM favorites WHERE server_key = ?", (identifier,))
            self.db.execute("DELETE FROM inventory WHERE server_key = ?", (identifier,))
            self.db.execute("DELETE FROM servers WHERE server_key = ?", (identifier,))
            active = self.db.execute("SELECT value FROM preferences WHERE name = 'server'").fetchone()
            if active and key(active[0]) == identifier:
                self.db.execute("DELETE FROM preferences WHERE name = 'server'")

    def items(self, server):
        return [(name, seen) for _, name, seen in self.history(server)]

    def history(self, server):
        return self.db.execute(
            "SELECT item_key, name, seen FROM items WHERE server_key = ? ORDER BY seen DESC, item_key",
            (key(server),),
        ).fetchall()

    def latest_reading(self, server):
        return self.db.execute("SELECT MAX(seen) FROM items WHERE server_key = ?", (key(server),)).fetchone()[0]

    def prices(self, server, name, item_id=None):
        row = self.db.execute("""
            SELECT average, average_quantity, average_at, offers, no_offers_at
            FROM items WHERE server_key = ? AND item_key = ?
        """, (key(server), self.item_key(name, item_id))).fetchone()
        return self.decode_prices(row)

    def server_prices(self, server):
        return {
            identifier: self.decode_prices(row)
            for identifier, *row in self.db.execute("""
                SELECT item_key, average, average_quantity, average_at, offers, no_offers_at
                FROM items WHERE server_key = ?
            """, (key(server),))
        }

    @staticmethod
    def decode_offers(offers):
        if offers is None:
            return None
        try:
            parsed = json.loads(offers)
        except json.JSONDecodeError:
            return None
        if not isinstance(parsed, dict):
            return None
        lots = {}
        for size, quote in parsed.items():
            try:
                lots[int(size)] = (quote[0], quote[1]) if quote is not None else (None, None)
            except (TypeError, ValueError, IndexError):
                continue
        return lots

    @staticmethod
    def decode_prices(row):
        if row is None:
            return Prices()
        average, quantity, average_at, offers, no_offers_at = row
        return Prices(
            average, quantity, average_at, Store.decode_offers(offers), no_offers_at,
        )

    @staticmethod
    def item_key(name, item_id):
        return key(name) if item_id is None else f"id:{item_id}"

    def save_reading(self, server, name, average, average_quantity, offers, seen=None, *, item_id=None,
                     migrate_name=False):
        seen = seen or datetime.now(timezone.utc).isoformat(timespec="microseconds")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            identifier = self.item_key(name, item_id)
            if item_id is not None and migrate_name:
                self.db.execute("""
                    UPDATE OR IGNORE items SET item_key = ? WHERE server_key = ? AND item_key = ?
                """, (identifier, key(server), key(name)))
            previous = self.prices(server, name, item_id)
            average_at = previous.average_at
            if average is not None and (average_at is None or seen >= average_at):
                average_at = seen
            else:
                average, average_quantity = previous.average, previous.average_quantity
            lots = previous.offers
            no_offers_at = previous.no_offers_at
            if offers is not None and (no_offers_at is None or seen >= no_offers_at):
                lots = dict(lots or {})
                if offers:
                    for size, price in offers.items():
                        if size not in lots or seen >= lots[size][1]:
                            lots[size] = (price, seen)
                else:
                    no_offers_at = seen
                    lots = {size: quote for size, quote in lots.items() if quote[1] > seen}
            self.db.execute("""
                INSERT INTO items VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (server_key, item_key) DO UPDATE SET
                    server = CASE WHEN excluded.seen >= items.seen THEN excluded.server ELSE items.server END,
                    name = CASE WHEN excluded.seen >= items.seen THEN excluded.name ELSE items.name END,
                    seen = MAX(items.seen, excluded.seen),
                    average = excluded.average, average_quantity = excluded.average_quantity,
                    average_at = excluded.average_at, offers = excluded.offers,
                    no_offers_at = excluded.no_offers_at
            """, (
                key(server), identifier, server, name, seen, average, average_quantity, average_at,
                json.dumps(lots) if lots is not None else None, no_offers_at,
            ))

    def recipe(self, name):
        row = self.db.execute("SELECT recipe FROM recipes WHERE item_key = ?", (key(name),)).fetchone()
        if row is None:
            return None
        data = json.loads(row[0])
        if data is None:
            return False
        return Recipe(data["quantity"], tuple(map(tuple, data["ingredients"])))

    def save_recipe(self, name, recipe):
        with self.db:
            if recipe is None:
                self.db.execute("DELETE FROM recipes WHERE item_key = ?", (key(name),))
                return
            data = None if recipe is False else {
                "quantity": recipe.quantity, "ingredients": recipe.ingredients,
            }
            self.db.execute("INSERT OR REPLACE INTO recipes VALUES (?, ?)", (key(name), json.dumps(data)))
