import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from rvx_bot.bookmark_store import BookmarkStore
from rvx_bot.language_store import LanguageStore


class BookmarkStoreTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "languages.db"
        self.languages = LanguageStore(self.path)
        self.languages.initialize()
        self.languages.set(12, "uk")
        self.store = BookmarkStore(self.path)
        self.store.initialize()

    def test_concurrent_saves_create_one_bookmark_and_preserve_its_date_and_body(self):
        body = "Що сталося\nПодія\n\nПрочитані джерела\nhttps://example.org/article"
        with patch("rvx_bot.bookmark_store.time.time", return_value=1_760_000_000):
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: self.store.add(12, 50, body), range(6)))
        self.assertEqual(sum(results), 1)
        with patch("rvx_bot.bookmark_store.time.time", return_value=1_760_000_100):
            self.assertFalse(self.store.add(12, 50, "Другий текст"))
        reopened = BookmarkStore(self.path)
        reopened.initialize()
        bookmark_id = reopened.page(12, 0).entries[0].id
        item = reopened.get(12, bookmark_id)
        self.assertEqual(item.body, body)
        self.assertEqual(item.saved_at, 1_760_000_000)
        with closing(sqlite3.connect(self.path)) as connection:
            self.assertCountEqual(
                [row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                )],
                ["user_languages", "news_bookmarks"],
            )
        self.assertEqual(self.languages.get(12), "uk")

    def test_owner_filters_all_reads_deletes_and_pages(self):
        self.store.add(12, 50, "First owner")
        self.assertTrue(self.store.add(23, 50, "Second owner"))
        item = self.store.page(12, 0).entries[0]
        self.assertIsNone(self.store.get(23, item.id))
        self.assertFalse(self.store.delete(23, item.id))
        self.assertEqual(self.store.page(23, 0).entries[0].body, "Second owner")
        self.assertTrue(self.store.delete(12, item.id))
        self.assertFalse(self.store.delete(12, item.id))
        self.assertEqual(self.store.page(12, 9).index, 0)
        self.assertEqual(self.store.page(12, 9).entries, ())
        self.store.add(12, 50, "Saved again")
        self.assertNotEqual(self.store.page(12, 0).entries[0].id, item.id)

    def test_pages_sort_by_save_time_then_id(self):
        for message, saved_at in ((1, 9), (2, 11), (3, 10), (4, 10), (5, 12), (6, 13)):
            with patch("rvx_bot.bookmark_store.time.time", return_value=saved_at):
                self.store.add(12, message, str(message))
        self.assertEqual([item.body for item in self.store.page(12, 0).entries], ["6", "5", "2", "4", "3"])
        self.assertEqual([item.body for item in self.store.page(12, 1).entries], ["1"])
