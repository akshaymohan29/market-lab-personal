import sqlite3
import stat
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from lab import portfolio_bookmarks as book


class PortfolioBookmarksTest(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.database = Path(folder) / "bookmarks.sqlite3"
        self.enterContext(patch.object(book, "DATABASE", self.database))
        self.holding = {"name": "Fictional stock", "symbol": "SAMPLE", "kind": "equity",
                        "quantity": "5", "average": "100", "price": "110",
                        "plan": {"date": "2026-12-11", "fill": "100", "stop": "95",
                                 "confirmed": True, "at_open": True},
                        "photo": "discarded-test-image", "image_y": .16}
        self.payload = {"action": "save", "name": "My portfolio", "source": "snapshot",
                        "expected": 1, "captured": "2026-12-11", "broker_total": "550",
                        "rows": [self.holding]}

    def test_save_list_and_load_restore_metadata_without_images(self):
        self.assertEqual(book.saved_bookmarks()["bookmarks"], [])
        saved = book.update(self.payload)
        self.assertEqual(book.saved_bookmarks()["bookmarks"], [saved])
        loaded = book.update({"action": "load", "name": "my PORTFOLIO"})
        self.assertEqual((loaded["expected"], loaded["captured"], loaded["broker_total"]), (1, "2026-12-11", "550"))
        self.assertEqual(loaded["rows"][0]["plan"], self.holding["plan"])
        self.assertEqual(loaded["rows"][0]["quantity"], 5)
        self.assertNotIn("photo", loaded["rows"][0])
        self.assertNotIn("image_y", loaded["rows"][0])
        with closing(sqlite3.connect(self.database)) as db:
            self.assertNotIn("discarded-test-image", db.execute("SELECT snapshot FROM bookmarks").fetchone()[0])
        self.assertEqual(stat.S_IMODE(self.database.stat().st_mode) & 0o077, 0)

    def test_replacement_and_deletion_require_the_right_name(self):
        book.update(self.payload)
        replacement = {**self.payload, "rows": [{**self.holding, "quantity": "6"}]}
        with self.assertRaisesRegex(RuntimeError, "already exists"):
            book.update(replacement)
        self.assertEqual(book.update({"action": "load", "name": "My portfolio"})["rows"][0]["quantity"], 5)
        book.update({**replacement, "replace": True})
        self.assertEqual(book.update({"action": "load", "name": "My portfolio"})["rows"][0]["quantity"], 6)
        self.assertEqual(book.update({"action": "delete", "name": "My portfolio"}), {"deleted": True})
        self.assertEqual(book.saved_bookmarks()["bookmarks"], [])

    def test_invalid_holding_keeps_existing_snapshot(self):
        book.update(self.payload)
        with self.assertRaisesRegex(ValueError, "Holding 1"):
            book.update({**self.payload, "replace": True, "rows": [{**self.holding, "quantity": "-5"}]})
        self.assertEqual(book.update({"action": "load", "name": "My portfolio"})["rows"][0]["quantity"], 5)
