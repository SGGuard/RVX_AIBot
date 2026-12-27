from dataclasses import dataclass

from .calculator import POSITION_DECIMALS, RiskResult, format_value


@dataclass(frozen=True)
class RiskCopy:
    title: str
    fields: dict[str, str]
    skip_take: str
    skip_fee: str
    budget: str
    quantity: str
    cost: str
    loss: str
    profit: str
    capped: str
    zero: str
    no_reward: str
    warning: str


RISK_COPY = {
    "ru": RiskCopy(
        "Управление риском",
        {
            "deposit": "Введи размер депозита в USD, больше нуля.",
            "risk_percent": "Введи риск в процентах от депозита, больше 0 и не больше 100.",
            "entry": "Введи цену входа в USD, больше нуля.",
            "stop": "Введи цену стоп-лосса в USD, больше нуля и ниже входа.",
            "take_profit": "Введи цену тейк-профита в USD, выше входа, или пропусти этот шаг.",
            "buy_fee": "Введи комиссию покупки в процентах, от 0 до 100, не включая 100.",
            "sell_fee": "Введи комиссию продажи в процентах, от 0 до 100, не включая 100.",
        },
        "Без тейк-профита", "Оставить 0%",
        "Допустимый убыток, USD", "Количество монет", "Стоимость с комиссией покупки, USD",
        "Убыток при исполнении стопа, USD", "Чистая прибыль при тейке, USD",
        "Размер позиции ограничен депозитом.",
        "При округлении количества вниз до 12 знаков позиция получается нулевой.",
        "Тейк-профит не даёт чистой прибыли после комиссий.",
        "Расчёт для спотового лонга. Фактический убыток может отличаться из-за проскальзывания и условий исполнения стопа.",
    ),
    "uk": RiskCopy(
        "Управління ризиком",
        {
            "deposit": "Введи розмір депозиту в USD, більший за нуль.",
            "risk_percent": "Введи ризик у відсотках від депозиту, більший за 0 і не більший за 100.",
            "entry": "Введи ціну входу в USD, більшу за нуль.",
            "stop": "Введи ціну стоп-лосу в USD, більшу за нуль і нижчу за вхід.",
            "take_profit": "Введи ціну тейк-профіту в USD, вищу за вхід, або пропусти цей крок.",
            "buy_fee": "Введи комісію купівлі у відсотках, від 0 до 100, не включаючи 100.",
            "sell_fee": "Введи комісію продажу у відсотках, від 0 до 100, не включаючи 100.",
        },
        "Без тейк-профіту", "Залишити 0%",
        "Допустимий збиток, USD", "Кількість монет", "Вартість із комісією купівлі, USD",
        "Збиток у разі виконання стопа, USD", "Чистий прибуток за тейком, USD",
        "Розмір позиції обмежено депозитом.",
        "Після округлення кількості вниз до 12 знаків позиція виходить нульовою.",
        "Тейк-профіт не дає чистого прибутку після комісій.",
        "Розрахунок для спотового лонгу. Фактичний збиток може відрізнятися через прослизання й умови виконання стопа.",
    ),
    "en": RiskCopy(
        "Risk management",
        {
            "deposit": "Enter a USD deposit greater than zero.",
            "risk_percent": "Enter a percentage of the deposit, greater than 0 and no more than 100.",
            "entry": "Enter a USD entry price greater than zero.",
            "stop": "Enter a USD stop-loss price above zero and below the entry.",
            "take_profit": "Enter a USD take-profit price above the entry, or skip this step.",
            "buy_fee": "Enter a buy fee from 0% up to, but excluding, 100%.",
            "sell_fee": "Enter a sell fee from 0% up to, but excluding, 100%.",
        },
        "Skip take-profit", "Use 0%",
        "Risk budget, USD", "Coin quantity", "Position cost including buy fee, USD",
        "Loss if the stop fills, USD", "Net profit at take-profit, USD",
        "The deposit limits the position size.",
        "Rounding down to 12 decimal places leaves a zero-size position.",
        "The take-profit produces no net profit after fees.",
        "For a spot long position. Actual loss can differ because of slippage and how the stop is executed.",
    ),
}


def risk_result_text(result: RiskResult, language: str) -> str:
    copy = RISK_COPY[language]
    lines = [
        f"{copy.budget}: {format_value(result.risk_budget, language)}",
        f"{copy.quantity}: {format_value(result.quantity, language, places=POSITION_DECIMALS)}",
        f"{copy.cost}: {format_value(result.cost, language)}",
        f"{copy.loss}: {format_value(result.stop_loss, language)}",
    ]
    if result.profit is not None:
        lines.append(f"{copy.profit}: {format_value(result.profit, language, signed=True)}")
        if result.reward_per_risk is not None:
            ratio = format_value(result.reward_per_risk, language, places=6)
            prefix = "≈" if ratio.startswith("≈") else ""
            if ratio == "≈0":
                ratio = f"{result.reward_per_risk:.4g}"
                if language != "en":
                    ratio = ratio.replace(".", ",")
                prefix = "≈"
            lines.append(f"Risk/Reward: {prefix}1:{ratio.removeprefix('≈')}")
        elif result.quantity:
            lines.append(copy.no_reward)
    if result.deposit_limited:
        lines.append(copy.capped)
    if not result.quantity:
        lines.append(copy.zero)
    return f"{copy.title}\n\n" + "\n".join(lines) + f"\n\n{copy.warning}"
