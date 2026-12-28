import sqlite3
from contextlib import closing
from pathlib import Path


CATEGORIES = ("cpi", "ppi", "jobs", "jolts", "gdp", "pce", "fomc")


class MacroAlertStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self):
        return closing(sqlite3.connect(self.path, timeout=2))

    def initialize(self) -> None:
        with self._connect() as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS macro_subscriptions (
                    user_id INTEGER NOT NULL,
                    category TEXT NOT NULL,
                    language TEXT NOT NULL,
                    PRIMARY KEY (user_id, category)
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS macro_deliveries (
                    user_id INTEGER NOT NULL,
                    event_id TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('attempted', 'sent', 'failed', 'unknown')),
                    PRIMARY KEY (user_id, event_id)
                )
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS macro_subscriptions_category ON macro_subscriptions(category)
            """)

    def subscriptions(self, user_id: int) -> set[str]:
        with self._connect() as connection:
            return {row[0] for row in connection.execute(
                "SELECT category FROM macro_subscriptions WHERE user_id = ?", (user_id,),
            )}

    def active_categories(self) -> set[str]:
        with self._connect() as connection:
            return {row[0] for row in connection.execute("SELECT DISTINCT category FROM macro_subscriptions")}

    def set_subscription(self, user_id: int, category: str, enabled: bool, language: str) -> None:
        if category not in CATEGORIES:
            raise ValueError("Unknown macro category")
        with self._connect() as connection, connection:
            if enabled:
                connection.execute(
                    "INSERT OR IGNORE INTO macro_subscriptions (user_id,category,language) VALUES (?,?,?)",
                    (user_id, category, language),
                )
            else:
                connection.execute(
                    "DELETE FROM macro_subscriptions WHERE user_id = ? AND category = ?", (user_id, category),
                )

    def disable_all(self, user_id: int) -> None:
        with self._connect() as connection, connection:
            connection.execute("DELETE FROM macro_subscriptions WHERE user_id = ?", (user_id,))

    def recipients(self, category: str, event_id: str) -> list[tuple[int, str]]:
        with self._connect() as connection:
            return connection.execute("""
                SELECT subscription.user_id, subscription.language
                FROM macro_subscriptions AS subscription
                WHERE subscription.category = ? AND NOT EXISTS (
                    SELECT 1 FROM macro_deliveries AS delivery
                    WHERE delivery.user_id = subscription.user_id AND delivery.event_id = ?
                )
            """, (category, event_id)).fetchall()

    def claim(self, user_id: int, category: str, event_id: str) -> bool:
        with self._connect() as connection, connection:
            result = connection.execute("""
                INSERT OR IGNORE INTO macro_deliveries (user_id, event_id, status)
                SELECT ?, ?, 'attempted' WHERE EXISTS (
                    SELECT 1 FROM macro_subscriptions WHERE user_id = ? AND category = ?
                )
            """, (user_id, event_id, user_id, category))
            return result.rowcount == 1

    def finish(self, user_id: int, event_id: str, status: str) -> None:
        with self._connect() as connection, connection:
            connection.execute("""
                UPDATE macro_deliveries SET status = ?
                WHERE user_id = ? AND event_id = ? AND status = 'attempted'
            """, (status, user_id, event_id))
