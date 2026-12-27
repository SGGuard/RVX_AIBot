from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rvx_bot.watchlist_store import WATCHLIST_LIMIT, WatchlistStore


class WatchlistStoreTests(unittest.TestCase):
    def test_limit_is_atomic_and_duplicate_saves_are_idempotent(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "languages.db"
            store = WatchlistStore(path)
            store.initialize()
            with ThreadPoolExecutor(max_workers=6) as pool:
                results = list(pool.map(lambda index: store.add(42, f"coin-{index}"), range(25)))
            self.assertEqual(sum(results), WATCHLIST_LIMIT)
            saved = store.list_ids(42)
            self.assertEqual(len(saved), WATCHLIST_LIMIT)
            self.assertTrue(store.add(42, saved[0]))
            self.assertFalse(store.add(42, "new-coin"))

            self.assertTrue(store.add(51, saved[0]))
            store.remove(51, saved[1])
            self.assertEqual(store.list_ids(51), [saved[0]])
            store.remove(42, saved[0])
            self.assertEqual(store.list_ids(51), [saved[0]])
            self.assertTrue(store.add(42, "new-coin"))

            reopened = WatchlistStore(path)
            reopened.initialize()
            self.assertEqual(len(reopened.list_ids(42)), WATCHLIST_LIMIT)
            self.assertIn("new-coin", reopened.list_ids(42))
            self.assertEqual(reopened.list_ids(51), [saved[0]])
