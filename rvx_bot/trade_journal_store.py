import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from .trade_journal import Trade, TradeStats, trade_stats


PAGE_SIZE = 5


def _trade(row: tuple) -> Trade:
    return Trade(row[0], *(Decimal(value) for value in row[1:6]), date.fromisoformat(row[6]))


def _values(trade: Trade) -> tuple[str, ...]:
    return (
        trade.coin_id, str(trade.quantity), str(trade.buy), str(trade.sell),
        str(trade.buy_fee), str(trade.sell_fee), trade.traded_on.isoformat(),
    )


@dataclass(frozen=True)
class TradeEntry:
    id: int
    trade: Trade


@dataclass(frozen=True)
class TradePage:
    entries: tuple[TradeEntry, ...]
    index: int
    pages: int


class TradeJournalStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def _connect(self):
        return closing(sqlite3.connect(self.path, timeout=2))

    def initialize(self) -> None:
        with self._connect() as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS journal_trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    request_key TEXT NOT NULL,
                    coin_id TEXT NOT NULL,
                    quantity TEXT NOT NULL,
                    buy TEXT NOT NULL,
                    sell TEXT NOT NULL,
                    buy_fee TEXT NOT NULL,
                    sell_fee TEXT NOT NULL,
                    traded_on TEXT NOT NULL,
                    UNIQUE(user_id, request_key)
                );
                CREATE INDEX IF NOT EXISTS journal_trades_owner_date
                    ON journal_trades(user_id, traded_on DESC, id DESC);
            """)

    def add(self, user_id: int, request_key: str, trade: Trade) -> None:
        with self._connect() as db, db:
            db.execute("""
                INSERT INTO journal_trades
                    (user_id, request_key, coin_id, quantity, buy, sell, buy_fee, sell_fee, traded_on)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, request_key) DO NOTHING
            """, (user_id, request_key, *_values(trade)))

    def get(self, user_id: int, entry_id: int) -> TradeEntry | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT coin_id, quantity, buy, sell, buy_fee, sell_fee, traded_on "
                "FROM journal_trades WHERE user_id = ? AND id = ?", (user_id, entry_id),
            ).fetchone()
            return TradeEntry(entry_id, _trade(row)) if row else None

    def page(self, user_id: int, index: int) -> TradePage:
        with self._connect() as db, db:
            db.execute("BEGIN")
            count = db.execute("SELECT COUNT(*) FROM journal_trades WHERE user_id = ?", (user_id,)).fetchone()[0]
            pages = max(1, (count + PAGE_SIZE - 1) // PAGE_SIZE)
            index = min(max(0, index), pages - 1)
            rows = db.execute("""
                SELECT id, coin_id, quantity, buy, sell, buy_fee, sell_fee, traded_on
                FROM journal_trades WHERE user_id = ?
                ORDER BY traded_on DESC, id DESC LIMIT ? OFFSET ?
            """, (user_id, PAGE_SIZE, index * PAGE_SIZE))
            return TradePage(tuple(TradeEntry(row[0], _trade(row[1:])) for row in rows), index, pages)

    def stats(self, user_id: int) -> TradeStats:
        with self._connect() as db:
            rows = db.execute(
                "SELECT coin_id, quantity, buy, sell, buy_fee, sell_fee, traded_on FROM journal_trades WHERE user_id = ?",
                (user_id,),
            )
            return trade_stats(_trade(row) for row in rows)

    def update(self, user_id: int, entry_id: int, trade: Trade) -> bool:
        with self._connect() as db, db:
            result = db.execute("""
                UPDATE journal_trades
                SET coin_id = ?, quantity = ?, buy = ?, sell = ?, buy_fee = ?, sell_fee = ?, traded_on = ?
                WHERE user_id = ? AND id = ?
            """, (*_values(trade), user_id, entry_id))
            return result.rowcount == 1

    def delete(self, user_id: int, entry_id: int) -> bool:
        with self._connect() as db, db:
            result = db.execute("DELETE FROM journal_trades WHERE user_id = ? AND id = ?", (user_id, entry_id))
            return result.rowcount == 1
