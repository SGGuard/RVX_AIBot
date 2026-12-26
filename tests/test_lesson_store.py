from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from rvx_bot.bookmark_store import BookmarkStore
from rvx_bot.language_store import LanguageStore
from rvx_bot.lesson_store import LessonStore


class LessonStoreTests(TestCase):
    def test_progress_is_idempotent_per_user_and_coexists_with_existing_data(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / "languages.db"
            languages = LanguageStore(database)
            languages.initialize()
            languages.set(42, "ru")
            bookmarks = BookmarkStore(database)
            bookmarks.initialize()
            bookmarks.add(42, 8, "Saved news")

            lessons = LessonStore(database)
            lessons.initialize()
            lessons.mark_correct(42, "crypto", 0)
            lessons.mark_correct(42, "crypto", 0)
            lessons.mark_correct(42, "blockchain", 1)
            lessons.mark_correct(51, "crypto", 1)
            languages.set(42, "uk")

            restarted = LessonStore(database)
            restarted.initialize()
            self.assertEqual(restarted.answers(42), {"crypto": {0}, "blockchain": {1}})
            self.assertEqual(restarted.answers(51), {"crypto": {1}})
            self.assertEqual(restarted.answers(52), {})
            self.assertEqual(languages.get(42), "uk")
            self.assertEqual(bookmarks.page(42, 0).entries[0].body, "Saved news")
