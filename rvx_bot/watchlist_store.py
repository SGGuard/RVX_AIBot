import sqlite3
from contextlib import closing
from pathlib import Path


WATCHLIST_LIMIT = 20


class WatchlistStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self):
        return closing(sqlite3.connect(self.path, timeout=2))

    def initialize(self) -> None:
        with self._connect() as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS market_watchlist (
                    user_id INTEGER NOT NULL,
                    coin_id TEXT NOT NULL,
                    PRIMARY KEY (user_id, coin_id)
                )
            """)

    def list_ids(self, user_id: int) -> list[str]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT coin_id FROM market_watchlist WHERE user_id = ? ORDER BY coin_id", (user_id,),
            ).fetchall()
        return [coin_id for (coin_id,) in rows]

    def add(self, user_id: int, coin_id: str) -> bool:
        """Return whether the coin is saved after this operation."""
        with self._connect() as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute(
                "SELECT 1 FROM market_watchlist WHERE user_id = ? AND coin_id = ?", (user_id, coin_id),
            ).fetchone():
                return True
            result = connection.execute(
                "INSERT INTO market_watchlist (user_id, coin_id) "
                "SELECT ?, ? WHERE (SELECT COUNT(*) FROM market_watchlist WHERE user_id = ?) < ?",
                (user_id, coin_id, user_id, WATCHLIST_LIMIT),
            )
            return result.rowcount == 1

    def remove(self, user_id: int, coin_id: str) -> None:
        with self._connect() as connection, connection:
            connection.execute("DELETE FROM market_watchlist WHERE user_id = ? AND coin_id = ?", (user_id, coin_id))
