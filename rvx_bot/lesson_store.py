import sqlite3
from contextlib import closing
from pathlib import Path


class LessonStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self):
        return closing(sqlite3.connect(self.path, timeout=2))

    def initialize(self) -> None:
        with self._connect() as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS lesson_progress (
                    user_id INTEGER NOT NULL,
                    lesson_id TEXT NOT NULL,
                    question_index INTEGER NOT NULL CHECK (question_index >= 0),
                    PRIMARY KEY (user_id, lesson_id, question_index)
                )
            """)

    def answers(self, user_id: int) -> dict[str, set[int]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT lesson_id, question_index FROM lesson_progress WHERE user_id = ?", (user_id,),
            ).fetchall()
        answers: dict[str, set[int]] = {}
        for lesson_id, question_index in rows:
            answers.setdefault(lesson_id, set()).add(question_index)
        return answers

    def mark_correct(self, user_id: int, lesson_id: str, question_index: int) -> None:
        with self._connect() as connection, connection:
            connection.execute(
                "INSERT INTO lesson_progress (user_id, lesson_id, question_index) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id, lesson_id, question_index) DO NOTHING",
                (user_id, lesson_id, question_index),
            )
