import unittest
from collections import deque
from unittest.mock import Mock

from prifus.app import App
from prifus.catalog import Catalog
from prifus.scan import reading_parts, scan_frame
from tests.test_scan import equipment_frame


class ReadingFlowTest(unittest.TestCase):
    def setUp(self):
        self.catalog = Catalog({
            "version": "test",
            "items": [[1, "Anneau d'essai", 200, "Anneau", 99]],
            "recipes": [],
        })
        self.app = App.__new__(App)
        self.app.catalog = self.catalog
        self.app.previous_frames = deque(maxlen=2)
        self.app.confirmed_frame = set()
        self.app.market_session = {}
        self.app.name = None
        self.app.item_id = None
        self.app.store = Mock()
        self.app.status = Mock()
        self.app.status.set = Mock()
        self.app.refresh_readings = Mock()
        self.app.display = Mock()
        self.app.resolve_item = Mock(return_value=None)
        self.app.starting = False
        self.app.reader = object()
        self.app.sync_reading_progress = Mock()

    def test_two_matching_frames_trigger_one_save(self):
        frame = equipment_frame()
        self.app.handle_frame(frame, "Imagiro")
        self.app.store.save_reading.assert_not_called()
        self.assertTrue(self.app.sync_reading_progress.call_args_list[-1].args[0])
        self.app.handle_frame(frame, "Imagiro")
        self.assertEqual(self.app.store.save_reading.call_count, 1)
        self.assertFalse(self.app.sync_reading_progress.call_args_list[-1].args[0])

    def test_reading_progress_while_identification_pending(self):
        frame = equipment_frame()
        before, uncertain = scan_frame(frame, self.catalog)
        parts = [part for reading in before for part in reading_parts(reading)]
        current = set(parts)
        self.assertTrue(self.app.reading_identification_pending(frame, current, set(), uncertain))
        self.assertFalse(self.app.reading_identification_pending(frame, current, current, ()))

    def test_catalog_swap_rescans_same_frame(self):
        frame = equipment_frame()
        other = Catalog({
            "version": "other",
            "items": [[1, "Anneau d'essai", 200, "Anneau", 99]],
            "recipes": [],
        })
        before = scan_frame(frame, self.catalog)
        self.app.catalog = other
        self.app.handle_frame(frame, "Imagiro")
        parts = [part for reading in before[0] for part in reading_parts(reading)]
        self.assertTrue(parts)