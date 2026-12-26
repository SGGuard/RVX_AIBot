import sqlite3
from contextlib import closing
from pathlib import Path


class PracticeStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self):
        return closing(sqlite3.connect(self.path, timeout=2))

    def initialize(self) -> None:
        with self._connect() as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS practice_progress (
                    user_id INTEGER NOT NULL,
                    exercise_id TEXT NOT NULL,
                    PRIMARY KEY (user_id, exercise_id)
                )
            """)

    def completed(self, user_id: int) -> set[str]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT exercise_id FROM practice_progress WHERE user_id = ?", (user_id,),
            ).fetchall()
        return {exercise_id for (exercise_id,) in rows}

    def mark_completed(self, user_id: int, exercise_id: str) -> None:
        with self._connect() as connection, connection:
            connection.execute(
                "INSERT INTO practice_progress (user_id, exercise_id) VALUES (?, ?) "
                "ON CONFLICT(user_id, exercise_id) DO NOTHING",
                (user_id, exercise_id),
            )
