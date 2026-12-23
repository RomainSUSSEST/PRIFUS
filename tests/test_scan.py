import unittest
from collections import deque
from pathlib import Path
from unittest.mock import Mock

from prifus.app import App
from prifus.catalog import Catalog, build_catalog
from prifus.model import Store
from prifus.scan import Reading, scan_frame


def line(y, *words):
    return [[text, x, y, len(text) * 7, 12] for text, x in words]


def equipment_frame():
    return {"lines": [
        line(60, ("Anneau", 100), ("d’essai", 151)),
        line(84, ("Niv.", 100), ("200", 135), ("Anneau", 172)),
        line(110, ("Prix", 100), ("moyen", 136), (":", 181), ("125", 195), ("000*", 223)),
        line(216, ("Lot", 75), ("Prix", 307)),
        line(254, ("1", 99)),
        line(254, ("6", 237), ("000", 252)),
        line(254, ("ACHETER", 361)),
        line(300, ("1", 99), ("5", 237), ("900", 252), ("ACHETER", 361)),
        line(346, ("10", 99), ("50", 230), ("000", 252), ("ACHETER", 361)),
    ]}


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.catalog = Catalog({
            "version": "test",
            "items": [[1, "Anneau d'essai", 200, "Anneau", 99], [2, "Bois d'essai", 1, "Bois", 100]],
            "recipes": [[1, 1, [[2, 8]]]],
        })

    def test_catalogue_search_includes_unpriced_items_and_matches_normalized_words(self):
        self.assertEqual(self.catalog.search(""), [1, 2])
        self.assertEqual(self.catalog.search("ESSAI bois"), [2])
        self.assertEqual(self.catalog.ingredients, {2})

    def test_catalogue_list_omits_items_unrelated_to_craft(self):
        catalog = Catalog({
            "version": "test",
            "items": [
                [1, "Fabriqué", 1, "Anneau", 1],
                [2, "Ingrédient", 1, "Bois", 2],
                [3, "Hors craft", 1, "Divers", 3],
            ],
            "recipes": [[1, 1, [[2, 1]]]],
        })
        self.assertEqual(catalog.search(""), [1, 2])
        self.assertEqual(catalog.craft_scope, frozenset({1, 2}))
        self.assertIn(3, catalog.items)
        self.assertNotIn(3, catalog.alphabetical)

    def test_reads_market_columns_across_independent_ocr_lines(self):
        result, uncertain = scan_frame(equipment_frame(), self.catalog)
        self.assertEqual(result, (Reading(self.catalog.items[1], 125_000, ((1, 5900), (10, 50_000))),))
        self.assertFalse(uncertain)

    def test_reads_lot_quantities_omitted_from_the_full_panel(self):
        frame = equipment_frame()
        frame["lines"] = frame["lines"][:4] + [
            line(254, ("1", 243), ("999", 256), ("555", 289)),
            line(300, ("1", 243), ("999", 256), ("999", 289)),
            line(346, ("1", 243), ("500", 256), ("000", 289)),
        ]
        readings, _ = scan_frame(frame, self.catalog)
        self.assertEqual(readings[0].offers, ())

        frame["markets"] = [{
            "lot": [75, 216],
            "lines": frame["lines"][4:] + [line(254, ("1", 99)), line(300, ("1", 99))],
        }]
        readings, uncertain = scan_frame(frame, self.catalog)
        self.assertEqual(readings, (Reading(self.catalog.items[1], 125_000, ((1, 1_999_555),)),))
        self.assertFalse(uncertain)

        frame["markets"][0]["focused"] = frame["markets"][0]["lines"]
        frame["markets"][0]["lines"] = frame["lines"][4:] + [line(398, ("texte", 99))]
        focused_readings, focused_uncertain = scan_frame(frame, self.catalog)
        self.assertEqual((focused_readings, focused_uncertain), (readings, uncertain))

    def test_reads_item_header_when_ocr_puts_an_icon_before_the_level(self):
        frame = equipment_frame()
        frame["lines"][1].insert(0, ["('C", 34, 77, 25, 20])
        readings, uncertain = scan_frame(frame, self.catalog)
        self.assertEqual(readings, (Reading(self.catalog.items[1], 125_000, ((1, 5900), (10, 50_000))),))
        self.assertFalse(uncertain)

    def test_reads_market_without_lot_heading_only_with_visible_quantity_and_button(self):
        frame = equipment_frame()
        frame["lines"] = frame["lines"][:3] + [
            line(216, ("Prix", 307)),
            line(254, ("1", 99), ("494", 266), ("996", 300), ("Acheter", 360)),
            line(300, ("10", 99), ("420", 266), ("996", 300)),
            line(346, ("410", 266), ("996", 300), ("Acheter", 360)),
            line(392, ("100", 99), ("401", 266), ("Acheter", 360)),
        ]
        readings, uncertain = scan_frame(frame, self.catalog)
        self.assertEqual(readings, (Reading(self.catalog.items[1], 125_000, ((1, 494_996),)),))
        self.assertFalse(uncertain)

    def test_reads_market_without_the_average_label(self):
        frame = equipment_frame()
        del frame["lines"][2]
        readings, uncertain = scan_frame(frame, self.catalog)
        self.assertEqual(readings, (Reading(self.catalog.items[1], offers=((1, 5900), (10, 50_000))),))
        self.assertFalse(uncertain)

    def test_app_saves_confirmed_lot_despite_a_missed_frame_and_unstable_average(self):
        app = App.__new__(App)
        app.catalog = self.catalog
        app.starting = False
        app.reader = object()
        app.reading_progress = Mock()
        app.store = Store(Path(":memory:"))
        self.addCleanup(app.store.db.close)
        app.previous_frames, app.confirmed_frame, app.market_session = deque(maxlen=2), set(), {}
        app.name = app.item_id = None
        app.resolve_item = Mock(return_value=None)
        app.status, app.refresh_readings, app.display = Mock(), Mock(), Mock()
        app.starting = False
        app.reader = object()
        app.sync_reading_progress = Mock()
        server = "Test"
        item = self.catalog.items[1]
        first = equipment_frame()
        first["lines"].pop()
        app.handle_frame(first, server)
        self.assertIsNone(app.store.prices(server, item.name, item.id).offers)
        app.handle_frame({"lines": []}, server)
        last = equipment_frame()
        last["lines"][2] = line(110, ("Prix", 100), ("moyen", 136), ("120", 195), ("000", 223))
        app.handle_frame(last, server)
        prices = app.store.prices(server, item.name, item.id)
        self.assertEqual({size: price for size, (price, _) in prices.offers.items()}, {1: 5900})
        self.assertIsNone(prices.average)

    def test_reads_price_without_buy_button_and_records_unavailable_lots(self):
        frame = equipment_frame()
        frame["lines"] = frame["lines"][:4] + [
            line(254, ("1", 99)),
            line(254, ("465", 266), ("391*", 300)),
            line(300, ("10", 99), ("Aucune", 354), ("offre", 417)),
            line(346, ("100", 96), ("Aucune", 354), ("offre", 417)),
            line(392, ("1", 91), ("000", 103), ("Aucune", 354), ("offre", 417)),
        ]
        readings, uncertain = scan_frame(frame, self.catalog)
        self.assertEqual(readings[0].offers, ((1, 465391), (10, None), (100, None), (1000, None)))
        self.assertFalse(uncertain)

    def test_ignores_an_offer_with_its_last_digit_group_missing(self):
        frame = equipment_frame()
        frame["lines"] = frame["lines"][:4] + [
            line(254, ("1", 99), ("63", 276), ("891", 300), ("ACHETER", 373)),
            line(300, ("10", 99), ("624", 264), ("304", 300), ("ACHETER", 373)),
            line(346, ("100", 96), ("6", 255), ("222", 269), ("ACHETER", 373)),
        ]
        readings, _ = scan_frame(frame, self.catalog)
        self.assertEqual(readings[0].offers, ((1, 63891), (10, 624304)))

    def test_enlarged_view_does_not_replace_a_complete_price_with_its_last_group(self):
        frame = equipment_frame()
        frame["lines"] = frame["lines"][:4] + [line(254, ("1", 99), ("63", 276), ("891", 300))]
        frame["views"] = [{"lines": frame["lines"][:4] + [line(254, ("1", 99), ("891", 300))]}]
        readings, _ = scan_frame(frame, self.catalog)
        self.assertEqual(readings[0].offers, ((1, 63891),))

    def test_uncertain_header_does_not_get_a_price(self):
        frame = equipment_frame()
        frame["lines"][0] = line(60, ("Anneau", 100), ("inconnu", 151))
        readings, uncertain = scan_frame(frame, self.catalog)
        self.assertFalse(readings)
        self.assertEqual(uncertain, ("Anneau inconnu",))

    def test_recipe_and_tooltip_are_recognized_without_using_inventory_quantities(self):
        frame = {"lines": [
            line(15, ("Recettes", 220)),
            line(63, ("Anneau", 98), ("d’essai", 151)),
            line(82, ("Bijoutier", 99), ("Niv.", 161), ("200", 194)),
            line(115, ("0", 135), ("9", 157)),
            line(210, ("Bois", 129), ("d'essai", 165)),
            line(233, ("Niv.l", 129), ("Bois", 180)),
            line(340, ("PRIX", 12), ("MOYEN", 49)),
            line(340, ("94K", 91)),
            line(365, ("LOT", 12), ("752", 61)),
        ]}
        readings, uncertain = scan_frame(frame, self.catalog)
        self.assertEqual(readings, (Reading(self.catalog.items[1], recipe=True), Reading(self.catalog.items[2], 94)))
        self.assertFalse(uncertain)
        self.assertEqual(self.catalog.recipes[1], (1, ((2, 8),)))

    def test_catalogue_rejects_an_incomplete_export(self):
        records = {
            "objectsById": {"m_keys": {"Array": [1, 2]}},
            "references": {"RefIds": [{"data": {
                "resultId": 1, "ingredientIds": {"Array": [2]}, "quantities": {"Array": [8]},
            }}]},
        }
        items = [{
            "ankama_id": 1, "name": {"fr": "Anneau"}, "type": {"name": {"fr": "Anneau"}},
            "level": 200, "image": "https://example.invalid/99.png",
        }]
        with self.assertRaisesRegex(ValueError, "toutes les recettes"):
            build_catalog("test", items, records)
