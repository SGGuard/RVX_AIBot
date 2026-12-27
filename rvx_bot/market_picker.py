from collections.abc import Callable, Collection, Iterable

from telegram import InlineKeyboardButton

from .market import MarketCoin


def market_coin_label(coin_id: str, coin: MarketCoin | None) -> str:
    return f"{coin.symbol[:16]} · {coin_id[:24]}" if coin is not None else coin_id[:32]


def market_coin_buttons(
    coins: Iterable[MarketCoin], button: Callable[[str, str], InlineKeyboardButton], *, marked: Collection[str] = (),
) -> list[InlineKeyboardButton]:
    return [
        button(f"{'✓ ' if coin.id in marked else ''}{market_coin_label(coin.id, coin)}", coin.id)
        for coin in coins
    ]
