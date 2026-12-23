import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from prifus.model import (
    Prices, Quote, Recipe, ServerHasPrices, Store, craft_batches, craft_cost, format_amount, key, parse_amount,
    purchase, relative_date, shared_reading_date, total_quote,
)


class CraftBatchesTest(unittest.TestCase):
    def test_scale_quote_multiplies_value(self):
        from prifus.model import Quote, scale_quote

        original = Quote(10, market=True, date="2026-01-01T00:00:00+00:00")
        scaled = scale_quote(original, 4)
        self.assertEqual(scaled.value, 40)
        self.assertTrue(scaled.market)
    def test_batches_cover_wanted_output(self):
        self.assertEqual(craft_batches(10, 3), 4)
        self.assertEqual(craft_batches(1, 5), 1)
        self.assertEqual(craft_batches(5, 5), 1)


class PricesTest(unittest.TestCase):
    def test_dates_within_five_minutes_share_one_timestamp_and_keep_an_outlier(self):
        first = "2026-12-05T13:00:00+00:00"
        latest_in_group = "2026-12-05T13:05:00+00:00"
        outlier = "2026-12-05T14:00:00+00:00"
        self.assertEqual(
            shared_reading_date([outlier, first, None, latest_in_group]),
            (latest_in_group, [outlier, None, None, None]),
        )
        self.assertEqual(shared_reading_date([first, outlier]), (None, [first, outlier]))

    def test_numeric_display_leaves_room_for_the_currency_symbol(self):
        self.assertEqual(format_amount(19_750), "19\u202f750")
        self.assertEqual(format_amount(Decimal("129.30")), "129,3")
        self.assertEqual(format_amount(None), "- - -")

    def test_craft_totals_keep_missing_price_methods_independent(self):
        result = craft_cost([((120, 10), Decimal(80)), (None, Decimal(20))])
        self.assertIsNone(result.market)
        self.assertEqual(result.estimated, Decimal(100))
        self.assertEqual(result.missing_market, 1)
        self.assertEqual(craft_cost([((120, 10), None), ((15, 1), Decimal(20))]).market, 135)

    def test_only_complete_amounts_are_accepted(self):
        self.assertEqual(parse_amount("19\u202f750 K"), 19_750)
        self.assertIsNone(parse_amount(" "))
        for value in ("0", "12 30", "1 000 / 2 000", "Prix moyen 2 400"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_amount(value)

    def test_purchase_uses_indivisible_lots_and_compares_combinations(self):
        self.assertEqual(purchase({1: 9, 10: 30, 100: 62}, 11), (39, 11))
        self.assertEqual(purchase({1: 9, 10: 30, 100: 62}, 21), (69, 21))
        self.assertEqual(purchase({10: 30}, 11), (60, 20))
        self.assertEqual(purchase({1: 3, 10: 30}, 2), (6, 2))
        self.assertIsNone(purchase({}, 1))

    def test_bulk_price_uses_same_quantity_without_changing_purchase(self):
        date = "2026-12-14T11:00:00+00:00"
        bulk_date = "2026-12-14T10:00:00+00:00"
        prices = Prices(8, offers={1: (3500, date), 10: (30000, date), 100: (280000, bulk_date), 1000: (None, date)})
        quote = prices.quote(12)
        self.assertEqual(quote, Quote(37_000, True, date, ((10, 1), (1, 2))))
        self.assertEqual(prices.bulk_price(12, quote), Quote(33_600, date=bulk_date))
        self.assertEqual(prices.bulk_price(100, prices.quote(100)), Quote())
        self.assertEqual(prices.quote(0), Quote(0))
        self.assertEqual(Prices(8, offers={1: (None, date)}).quote(12).value, 96)
        self.assertIsNone(total_quote([quote, Prices().quote(2)]).value)
        self.assertEqual(total_quote([quote, Prices(8).quote(2)]), Quote(37_016, False, date))

    def test_bulk_price_rounds_up_and_requires_a_cheaper_larger_purchase(self):
        date = "2026-12-14T11:00:00+00:00"
        sylve = Prices(63_573, offers={1: (63_891, date), 10: (624_304, date), 100: (6_222_222, date)})
        self.assertEqual(sylve.bulk_price(1, sylve.quote(1)), Quote(62_223, date=date))
        prices = Prices(offers={1: (10, date), 10: (99, date)})
        self.assertEqual(prices.bulk_price(1, prices.quote(1)), Quote())
        self.assertEqual(prices.bulk_price(0, prices.quote(0)), Quote())
        only_bulk = Prices(offers={100: (280000, date)})
        self.assertEqual(only_bulk.bulk_price(12, only_bulk.quote(12)), Quote())

    def test_relative_dates_at_boundaries(self):
        now = datetime(2026, 12, 14, tzinfo=timezone.utc)
        for minutes, expected in ((0, "0min"), (59, "59min"), (60, "1h"), (1439, "23h"),
                                  (1440, "1j"), (2879, "1j"), (2880, "2j")):
            with self.subTest(minutes=minutes):
                self.assertEqual(relative_date((now - timedelta(minutes=minutes)).isoformat(), now), f"Il y a {expected}")


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(Path(":memory:"))
        self.addCleanup(self.store.close)

    def test_partial_readings_keep_independent_prices_on_the_same_server(self):
        self.store.save_reading("Imagiro", "Laine", 150, 10, {1: 22})
        self.store.save_reading(" Imagiro ", "laine", None, 1, {10: 90})
        self.store.save_reading("Orukam", "Laine", 250, 1, {1: 100})
        prices = self.store.prices("imagiro", "Laine")
        self.assertEqual(prices.estimated(3), Decimal(45))
        self.assertEqual(prices.buy(5), (110, 5))
        self.assertEqual(prices.buy(1), (22, 1))
        self.assertEqual(self.store.prices("orukam", "Laine").buy(1), (100, 1))

    def test_an_older_confirmation_does_not_restore_removed_offers(self):
        now = "2026-01-02T00:00:00.000000+00:00"
        before = "2026-01-01T00:00:00.000000+00:00"
        self.store.save_reading("Imagiro", "Laine", 170, 1, {}, now)
        self.store.save_reading("Imagiro", "Laine", 140, 1, {1: 2}, before)
        prices = self.store.prices("Imagiro", "Laine")
        self.assertEqual(prices.estimated(1), Decimal(170))
        self.assertEqual(prices.no_offers_at, now)
        self.assertEqual(prices.offers, {})

    def test_no_offer_updates_only_the_lot_read(self):
        before = "2026-01-01T00:00:00+00:00"
        now = "2026-01-02T00:00:00+00:00"
        self.store.save_reading("Imagiro", "Laine", 170, 1, {1: 2, 10: 11}, before)
        self.store.save_reading("Imagiro", "Laine", None, 1, {10: None, 100: None}, now)
        self.store.save_reading("Imagiro", "Laine", None, 1, {10: 7}, before)
        self.assertEqual(self.store.prices("Imagiro", "Laine").offers, {
            1: (2, before), 10: (None, now), 100: (None, now),
        })

    def test_favorite_quantity_persists(self):
        self.store.set_favorite("Imagiro", 7, "Anneau", False, quantity=5)
        self.assertEqual(self.store.favorites("Imagiro")[7], ("Anneau", False, 5))
        self.store.set_favorite("Imagiro", 7, "Anneau", False, quantity=12)
        self.assertEqual(self.store.favorites("Imagiro")[7][2], 12)

    def test_favorite_delete_when_excluded_none(self):
        self.store.set_favorite("Imagiro", 1, "Objet", False, quantity=3)
        self.store.set_favorite("Imagiro", 1, "Objet", None)
        self.assertEqual(self.store.favorites("Imagiro"), {})

    def test_legacy_favorites_table_gains_quantity_column(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "historique.sqlite3"
            import sqlite3
            db = sqlite3.connect(path)
            db.execute(
                "CREATE TABLE favorites (server_key TEXT, item_id INTEGER, name TEXT, "
                "excluded INTEGER NOT NULL, PRIMARY KEY (server_key, item_id))",
            )
            db.execute("INSERT INTO favorites VALUES ('imagiro', 1, 'Bois', 0)")
            db.commit()
            db.close()
            store = Store(path)
            try:
                self.assertEqual(store.favorites("Imagiro"), {1: ("Bois", False, 1)})
            finally:
                store.close()

    def test_favorites_and_inventory_are_scoped_to_the_server(self):
        self.store.set_active_server("Imagiro", added=("Orukam",))
        self.store.set_favorite("Imagiro", 10, "Laine", True)
        self.store.set_owned("Imagiro", "id:10", 12)
        self.assertEqual(self.store.favorites("imagiro"), {10: ("Laine", True, 1)})
        self.assertEqual(self.store.inventory("imagiro"), {"id:10": 12})
        self.assertEqual(self.store.favorites("Orukam"), {})
        self.assertEqual(self.store.inventory("Orukam"), {})
        with self.assertRaises(ServerHasPrices):
            self.store.delete_server("Imagiro")
        self.store.delete_server("Imagiro", confirmed=True)
        self.assertEqual(self.store.favorites("Imagiro"), {})
        self.assertEqual(self.store.inventory("Imagiro"), {})

    def test_migration_preserves_existing_prices_and_distinguishes_item_ids(self):
        self.store.save_reading("Imagiro", "Anneau", 170, 1, {1: 200})
        self.store.save_reading("Imagiro", "Anneau", None, 1, {10: 900}, item_id=10, migrate_name=True)
        self.store.save_reading("Imagiro", "Anneau", 300, 1, None, item_id=11)
        self.assertEqual(len(self.store.history("Imagiro")), 2)
        self.assertEqual(self.store.prices("Imagiro", "Anneau", 10).estimated(1), Decimal(170))
        self.assertEqual(self.store.prices("Imagiro", "Anneau", 10).buy(1), (200, 1))
        self.assertEqual(self.store.prices("Imagiro", "Anneau", 11).estimated(1), Decimal(300))
        self.assertIsNone(self.store.prices("Imagiro", "Anneau", 11).buy(1))

    def test_server_preferences_do_not_require_a_price_and_quotes_stay_separate(self):
        self.store.save_reading("Imagiro", "Laine", 170, 1, None, item_id=10)
        self.store.set_active_server(" Orukam ", added=("Brial",))
        self.assertEqual(self.store.active_server(), "Orukam")
        self.assertEqual(self.store.servers(), ["Brial", "Imagiro", "Orukam"])
        self.assertEqual(self.store.server_prices("Orukam"), {})
        self.assertEqual(self.store.server_prices("Imagiro")["id:10"].average, 170)

    def test_server_deletion_requires_confirmation_for_price_history(self):
        self.store.set_active_server("Imagiro", added=("Orukam",))
        self.store.save_reading("Imagiro", "Anneau", None, 1, {10: 900}, item_id=10)
        self.store.save_reading("Orukam", "Anneau", 140, 1, None, item_id=10)
        with self.assertRaises(ServerHasPrices):
            self.store.delete_server("Imagiro")
        self.assertEqual(self.store.active_server(), "Imagiro")
        self.assertEqual(self.store.prices("Imagiro", "Anneau", 10).buy(1), (900, 10))
        self.store.delete_server("Imagiro", confirmed=True)
        self.assertEqual(self.store.servers(), ["Orukam"])
        self.assertEqual(self.store.active_server(), "Orukam")
        self.assertEqual(self.store.history("Imagiro"), [])
        self.assertEqual(self.store.prices("Orukam", "Anneau", 10).average, 140)

    def test_server_without_prices_can_be_deleted_directly(self):
        self.store.set_active_server("Imagiro")
        self.store.save_reading("Imagiro", "Anneau", None, 1, {}, item_id=10)
        self.store.delete_server("Imagiro")
        self.assertEqual(self.store.active_server(), "")
        self.assertEqual(self.store.servers(), [])

    def test_window_placement_survives_reopening_with_signed_coordinates(self):
        placement = (-920, 60, -80, 790, True)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "historique.sqlite3"
            original = Store(path)
            try:
                self.assertIsNone(original.window_placement())
                original.set_window_placement(placement)
            finally:
                original.close()
            reopened = Store(path)
            try:
                self.assertEqual(reopened.window_placement(), placement)
            finally:
                reopened.close()

    def test_invalid_window_placement_is_ignored(self):
        for value in ("invalid", "[]", "[20, 50, 20, 800, false]", "[20, 50, 820, 800, 1]"):
            with self.subTest(value=value), self.store.db:
                self.store.db.execute("INSERT OR REPLACE INTO preferences VALUES ('window_placement', ?)", (value,))
                self.assertIsNone(self.store.window_placement())

    def test_theme_survives_reopening_and_server_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "historique.sqlite3"
            original = Store(path)
            original.save_settings("Imagiro", (), "Emerald Mine")
            original.set_active_server("Tylezia")
            original.close()
            reopened = Store(path)
            try:
                self.assertEqual(reopened.theme_name(), "Emerald Mine")
                self.assertEqual(reopened.active_server(), "Tylezia")
            finally:
                reopened.close()

    def test_corrupt_offers_json_keeps_average(self):
        now = "2026-01-02T00:00:00+00:00"
        self.store.save_reading("Imagiro", "Laine", 170, 1, {1: 2}, now)
        with self.store.db:
            self.store.db.execute(
                "UPDATE items SET offers = ? WHERE server_key = ? AND item_key = ?",
                ("{broken", key("Imagiro"), self.store.item_key("Laine", None)),
            )
        prices = self.store.prices("Imagiro", "Laine")
        self.assertEqual(prices.average, 170)
        self.assertIsNone(prices.offers)

    def test_file_database_uses_wal(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "historique.sqlite3"
            store = Store(path)
            try:
                self.assertEqual(store.db.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            finally:
                store.close()

    def test_history_and_recipe_states_survive_reopening(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "historique.sqlite3"
            original = Store(path)
            original.save_reading("Imagiro", "Coiffe", None, 1, None)
            original.save_recipe("Coiffe", Recipe(2, (("Laine", 8),)))
            original.save_recipe("Laine", False)
            original.close()
            reopened = Store(path)
            try:
                self.assertEqual(reopened.items("Imagiro")[0][0], "Coiffe")
                self.assertEqual(reopened.recipe("Coiffe"), Recipe(2, (("Laine", 8),)))
                self.assertIs(reopened.recipe("Laine"), False)
                self.assertIsNone(reopened.recipe("Cuir"))
            finally:
                reopened.close()
