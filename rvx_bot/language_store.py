import sqlite3
from contextlib import closing
from pathlib import Path

from .locales import COPY


class LanguageStore:
    def __init__(self, path: Path):
        self.path = path

    def initialize(self) -> None:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=2)) as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS user_languages "
                "(user_id INTEGER PRIMARY KEY, language TEXT NOT NULL)"
            )

    def get(self, user_id: int) -> str | None:
        with closing(sqlite3.connect(self.path, timeout=2)) as connection:
            row = connection.execute(
                "SELECT language FROM user_languages WHERE user_id = ?", (user_id,)
            ).fetchone()
        return row[0] if row and row[0] in COPY else None

    def set(self, user_id: int, language: str) -> None:
        if language not in COPY:
            raise ValueError("Unsupported language")
        with closing(sqlite3.connect(self.path, timeout=2)) as connection, connection:
            connection.execute(
                "INSERT INTO user_languages (user_id, language) VALUES (?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET language = excluded.language",
                (user_id, language),
            )
