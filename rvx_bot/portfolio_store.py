import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from .portfolio import Holding


PORTFOLIO_LIMIT = 20


class PortfolioStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self):
        return closing(sqlite3.connect(self.path, timeout=2))

    def initialize(self) -> None:
        with self._connect() as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS portfolio_holdings (
                    user_id INTEGER NOT NULL,
                    coin_id TEXT NOT NULL,
                    quantity TEXT NOT NULL,
                    buy_price TEXT NOT NULL,
                    PRIMARY KEY (user_id, coin_id)
                )
            """)

    def holdings(self, user_id: int) -> list[Holding]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT coin_id, quantity, buy_price FROM portfolio_holdings WHERE user_id = ? ORDER BY coin_id",
                (user_id,),
            )
            return [Holding(coin_id, Decimal(quantity), Decimal(price)) for coin_id, quantity, price in rows]

    def add(self, user_id: int, holding: Holding) -> str:
        with self._connect() as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute(
                "SELECT 1 FROM portfolio_holdings WHERE user_id = ? AND coin_id = ?", (user_id, holding.coin_id),
            ).fetchone():
                return "duplicate"
            result = connection.execute(
                "INSERT INTO portfolio_holdings (user_id, coin_id, quantity, buy_price) "
                "SELECT ?, ?, ?, ? WHERE (SELECT COUNT(*) FROM portfolio_holdings WHERE user_id = ?) < ?",
                (user_id, holding.coin_id, str(holding.quantity), str(holding.buy_price), user_id, PORTFOLIO_LIMIT),
            )
            return "saved" if result.rowcount else "limit"

    def update(self, user_id: int, holding: Holding) -> bool:
        with self._connect() as connection, connection:
            result = connection.execute(
                "UPDATE portfolio_holdings SET quantity = ?, buy_price = ? WHERE user_id = ? AND coin_id = ?",
                (str(holding.quantity), str(holding.buy_price), user_id, holding.coin_id),
            )
            return result.rowcount == 1

    def delete(self, user_id: int, coin_id: str) -> bool:
        with self._connect() as connection, connection:
            result = connection.execute(
                "DELETE FROM portfolio_holdings WHERE user_id = ? AND coin_id = ?", (user_id, coin_id),
            )
            return result.rowcount == 1
