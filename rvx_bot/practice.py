from dataclasses import dataclass


@dataclass(frozen=True)
class ExerciseText:
    title: str
    question: str
    choices: tuple[str, str, str]
    explanation: str


@dataclass(frozen=True)
class Exercise:
    correct: int
    text: dict[str, ExerciseText]


# Keys identify completed exercises in SQLite. Keep them stable across translations.
EXERCISES = {
    "price": Exercise(1, {
        "ru": ExerciseText(
            "Изменение цены", "Цена выросла с $0,80 до $1,00. В новости заявили рост на 35%. Каким был рост?",
            ("+35%", "+25%", "+20%"), "Рост считают от начальной цены: ($1,00 − $0,80) ÷ $0,80 × 100 = 25%. В новости рост завышен на 10 процентных пунктов.",
        ),
        "uk": ExerciseText(
            "Зміна ціни", "Ціна зросла з $0,80 до $1,00. У новині заявили про зростання на 35%. Яким було зростання?",
            ("+35%", "+25%", "+20%"), "Зростання рахують від початкової ціни: ($1,00 − $0,80) ÷ $0,80 × 100 = 25%. У новині зростання завищено на 10 відсоткових пунктів.",
        ),
        "en": ExerciseText(
            "Price change", "The price rose from $0.80 to $1.00. The news claims a 35% rise. How much did it rise?",
            ("+35%", "+25%", "+20%"), "Use the starting price as the base: ($1.00 − $0.80) ÷ $0.80 × 100 = 25%. The news overstates the rise by 10 percentage points.",
        ),
    }),
    "spot": Exercise(2, {
        "ru": ExerciseText(
            "Прибыль после комиссий", "Две монеты купили по $100 и продали по $110. Комиссия на покупке и продаже — по 0,1% в долларах. Какова чистая прибыль?",
            ("$20,00", "$19,80", "$19,58"), "Покупка стоила $200 + $0,20, продажа принесла $220 − $0,22. Чистая прибыль: $219,78 − $200,20 = $19,58.",
        ),
        "uk": ExerciseText(
            "Прибуток після комісій", "Дві монети купили по $100 і продали по $110. Комісія за купівлю та продаж — по 0,1% у доларах. Який чистий прибуток?",
            ("$20,00", "$19,80", "$19,58"), "Купівля коштувала $200 + $0,20, продаж приніс $220 − $0,22. Чистий прибуток: $219,78 − $200,20 = $19,58.",
        ),
        "en": ExerciseText(
            "Profit after fees", "Two coins were bought at $100 each and sold at $110 each. The fee is 0.1% on each side, paid in dollars. What is the net profit?",
            ("$20.00", "$19.80", "$19.58"), "The purchase cost $200 + $0.20. The sale returned $220 − $0.22. Net profit: $219.78 − $200.20 = $19.58.",
        ),
    }),
    "average": Exercise(0, {
        "ru": ExerciseText(
            "Средняя цена покупки", "Две монеты купили по $100 и одну за $130. Какова средняя цена за монету без комиссий?",
            ("$110", "$115", "$130"), "Раздели общую стоимость на количество монет: (2 × $100 + $130) ÷ 3 = $110 за монету. Комиссии не учитываются.",
        ),
        "uk": ExerciseText(
            "Середня ціна купівлі", "Дві монети купили по $100 і одну за $130. Яка середня ціна за монету без комісій?",
            ("$110", "$115", "$130"), "Поділи загальну вартість на кількість монет: (2 × $100 + $130) ÷ 3 = $110 за монету. Комісії не враховуємо.",
        ),
        "en": ExerciseText(
            "Average purchase price", "Two coins were bought at $100 each and one at $130. What was the average price per coin before fees?",
            ("$110", "$115", "$130"), "Divide the total cost by the number of coins: (2 × $100 + $130) ÷ 3 = $110 per coin, before fees.",
        ),
    }),
    "funding": Exercise(0, {
        "ru": ExerciseText(
            "Положительный funding", "Ставка funding по бессрочному фьючерсу положительная. Кто кому платит?",
            ("Лонги платят шортам", "Шорты платят лонгам", "Биржа платит обеим сторонам"),
            "При положительной ставке держатели лонгов платят держателям шортов. При отрицательной ставке платёж идёт в обратном направлении.",
        ),
        "uk": ExerciseText(
            "Додатний funding", "Ставка funding за безстроковим ф’ючерсом додатна. Хто кому платить?",
            ("Лонги платять шортам", "Шорти платять лонгам", "Біржа платить обом сторонам"),
            "За додатної ставки власники лонгів платять власникам шортів. За від’ємної ставки платіж іде у зворотному напрямку.",
        ),
        "en": ExerciseText(
            "Positive funding", "A perpetual futures contract has a positive funding rate. Who pays whom?",
            ("Longs pay shorts", "Shorts pay longs", "The exchange pays both sides"),
            "With a positive rate, long position holders pay short position holders. A negative rate reverses the payment direction.",
        ),
    }),
    "loss": Exercise(1, {
        "ru": ExerciseText(
            "Убыток спотовой позиции", "Спотовая позиция стоила $200. Цена упала на 5%. Каков убыток до комиссий?",
            ("$5", "$10", "$20"), "Позиция потеряла $200 × 0,05 = $10 и теперь стоит $190 до комиссий.",
        ),
        "uk": ExerciseText(
            "Збиток спотової позиції", "Спотова позиція коштувала $200. Ціна впала на 5%. Який збиток до комісій?",
            ("$5", "$10", "$20"), "Позиція втратила $200 × 0,05 = $10 і тепер коштує $190 до комісій.",
        ),
        "en": ExerciseText(
            "Spot position loss", "A spot position was worth $200. The price fell 5%. What was the loss before fees?",
            ("$5", "$10", "$20"), "The position lost $200 × 0.05 = $10, leaving a value of $190 before fees.",
        ),
    }),
}
