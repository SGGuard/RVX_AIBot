import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


PAGE_SIZE = 5


@dataclass(frozen=True)
class Bookmark:
    id: int
    body: str
    saved_at: int


@dataclass(frozen=True)
class BookmarkPage:
    entries: tuple[Bookmark, ...]
    index: int
    count: int


class BookmarkStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self):
        return closing(sqlite3.connect(self.path, timeout=2))

    def initialize(self) -> None:
        with self._connect() as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS news_bookmarks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    message_id INTEGER NOT NULL,
                    body TEXT NOT NULL,
                    saved_at INTEGER NOT NULL,
                    UNIQUE(user_id, message_id)
                )
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS news_bookmarks_owner_order
                ON news_bookmarks(user_id, saved_at DESC, id DESC)
            """)

    def add(self, user_id: int, message_id: int, body: str) -> bool:
        with self._connect() as connection, connection:
            result = connection.execute(
                "INSERT INTO news_bookmarks (user_id, message_id, body, saved_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(user_id, message_id) DO NOTHING",
                (user_id, message_id, body, int(time.time())),
            )
            return result.rowcount == 1

    @staticmethod
    def _count(connection: sqlite3.Connection, user_id: int) -> int:
        return connection.execute(
            "SELECT COUNT(*) FROM news_bookmarks WHERE user_id = ?", (user_id,),
        ).fetchone()[0]

    def count(self, user_id: int) -> int:
        with self._connect() as connection:
            return self._count(connection, user_id)

    def page(self, user_id: int, index: int) -> BookmarkPage:
        with self._connect() as connection, connection:
            connection.execute("BEGIN")
            total = self._count(connection, user_id)
            count = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
            index = max(0, min(index, count - 1))
            rows = connection.execute(
                "SELECT id, substr(body, 1, 180), saved_at FROM news_bookmarks "
                "WHERE user_id = ? ORDER BY saved_at DESC, id DESC LIMIT ? OFFSET ?",
                (user_id, PAGE_SIZE, index * PAGE_SIZE),
            ).fetchall()
        return BookmarkPage(tuple(Bookmark(*row) for row in rows), index, count)

    def get(self, user_id: int, bookmark_id: int) -> Bookmark | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT id, body, saved_at FROM news_bookmarks WHERE user_id = ? AND id = ?",
                (user_id, bookmark_id),
            ).fetchone()
        return Bookmark(*row) if row is not None else None

    def delete(self, user_id: int, bookmark_id: int) -> bool:
        with self._connect() as connection, connection:
            result = connection.execute(
                "DELETE FROM news_bookmarks WHERE user_id = ? AND id = ?", (user_id, bookmark_id),
            )
            return result.rowcount == 1
