import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path


ALERT_LIMIT = 10


@dataclass(frozen=True)
class PriceAlert:
    id: int
    user_id: int
    coin_id: str
    direction: str
    threshold: Decimal
    language: str
    created_at: float


class AlertStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self):
        return closing(sqlite3.connect(self.path, timeout=2))

    def initialize(self) -> None:
        with self._connect() as connection, connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS price_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    coin_id TEXT NOT NULL,
                    direction TEXT NOT NULL CHECK (direction IN ('up', 'down')),
                    threshold TEXT NOT NULL,
                    language TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('active', 'attempted', 'sent', 'unknown', 'failed'))
                );
                CREATE UNIQUE INDEX IF NOT EXISTS active_price_alert_identity
                    ON price_alerts(user_id, coin_id, direction, threshold) WHERE status = 'active';
            """)

    def active(self, user_id: int | None = None) -> list[PriceAlert]:
        query = """
            SELECT id, user_id, coin_id, direction, threshold, language, created_at
            FROM price_alerts WHERE status = 'active'
        """
        params = ()
        if user_id is not None:
            query += " AND user_id = ?"
            params = (user_id,)
        with self._connect() as connection:
            rows = connection.execute(query + " ORDER BY id", params)
            return [PriceAlert(id_, owner, coin, side, Decimal(price), language, created)
                    for id_, owner, coin, side, price, language, created in rows]

    def add(self, user_id: int, coin_id: str, direction: str, threshold: Decimal, language: str) -> str:
        price = format(threshold.normalize(), "f")
        with self._connect() as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute(
                "SELECT 1 FROM price_alerts WHERE user_id = ? AND coin_id = ? AND direction = ? "
                "AND threshold = ? AND status = 'active'", (user_id, coin_id, direction, price),
            ).fetchone():
                return "duplicate"
            result = connection.execute(
                "INSERT INTO price_alerts(user_id, coin_id, direction, threshold, language, created_at, status) "
                "SELECT ?, ?, ?, ?, ?, ?, 'active' "
                "WHERE (SELECT COUNT(*) FROM price_alerts WHERE user_id = ? AND status = 'active') < ?",
                (user_id, coin_id, direction, price, language, time.time(), user_id, ALERT_LIMIT),
            )
            return "created" if result.rowcount else "limit"

    def delete(self, user_id: int, alert_id: int) -> None:
        with self._connect() as connection, connection:
            connection.execute(
                "DELETE FROM price_alerts WHERE user_id = ? AND id = ? AND status = 'active'", (user_id, alert_id),
            )

    def claim(self, alert_id: int) -> bool:
        with self._connect() as connection, connection:
            return connection.execute(
                "UPDATE price_alerts SET status = 'attempted' WHERE id = ? AND status = 'active'", (alert_id,),
            ).rowcount == 1

    def finish(self, alert_id: int, status: str) -> None:
        with self._connect() as connection, connection:
            connection.execute(
                "UPDATE price_alerts SET status = ? WHERE id = ? AND status = 'attempted'", (status, alert_id),
            )
