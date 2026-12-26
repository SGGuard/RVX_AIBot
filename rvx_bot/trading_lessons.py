from .lessons import Lesson, LessonText, Question


TRADING_LESSONS = {
    "trade_spot": Lesson((1, 2), {
        "ru": LessonText(
            "Спотовая торговля и бессрочные фьючерсы",
            "На споте покупают или продают сам актив. Бессрочный фьючерс — контракт на изменение цены актива "
            "без даты истечения. Лонг выигрывает при росте цены, шорт — при снижении, если не учитывать издержки.",
            "За условные $100 можно купить 1 монету на споте. Лонг по бессрочному контракту на 1 монету "
            "при росте цены до $105 даёт $5 до издержек, но сама монета по контракту не приобретается.",
            (
                Question("Что приобретают при покупке на споте?", ("Бессрочный контракт", "Сам актив", "Право на гарантированный доход"),
                         "Спотовая покупка даёт сам актив. Бессрочный фьючерс даёт позицию, результат которой зависит от изменения цены."),
                Question("Какое движение выгодно шорту до издержек?", ("Рост цены", "Любое движение", "Снижение цены"),
                         "Результат шорта улучшается при падении цены. При её росте шорт несёт убыток до учёта издержек."),
            ),
        ),
        "uk": LessonText(
            "Спотова торгівля та безстрокові ф’ючерси",
            "На споті купують або продають сам актив. Безстроковий ф’ючерс — контракт на зміну ціни активу "
            "без дати закінчення. Лонг виграє від зростання ціни, шорт — від зниження, якщо не враховувати витрати.",
            "За умовні $100 можна купити 1 монету на споті. Лонг за безстроковим контрактом на 1 монету "
            "за зростання ціни до $105 дає $5 до витрат, але саму монету за контрактом не купують.",
            (
                Question("Що купують на споті?", ("Безстроковий контракт", "Сам актив", "Право на гарантований дохід"),
                         "Спотова купівля дає сам актив. Безстроковий ф’ючерс дає позицію, результат якої залежить від зміни ціни."),
                Question("Який рух вигідний шорту до витрат?", ("Зростання ціни", "Будь-який рух", "Зниження ціни"),
                         "Результат шорту поліпшується, коли ціна падає. Її зростання дає збиток до врахування витрат."),
            ),
        ),
        "en": LessonText(
            "Spot trading and perpetual futures",
            "Spot trades exchange the asset itself. A perpetual futures contract gives exposure to the asset’s price "
            "without a scheduled expiry. Before costs, longs benefit when the price rises and shorts benefit when it falls.",
            "At a hypothetical $100, a spot purchase buys one coin. A one-coin perpetual long gains $5 before costs "
            "if the price rises to $105. The contract does not buy the coin itself.",
            (
                Question("What do you buy in a spot purchase?", ("A perpetual contract", "The underlying asset", "A guaranteed return"),
                         "A spot purchase buys the asset. A perpetual contract gives you a position whose result depends on the price change."),
                Question("Which move benefits a short before costs?", ("A price increase", "Any movement", "A price decline"),
                         "A short benefits when the price falls. A rise produces a loss before costs."),
            ),
        ),
    }),
    "trade_orders": Lesson((0, 2), {
        "ru": LessonText(
            "Рыночные, лимитные и стоп-ордера",
            "Рыночный ордер исполняется по доступным ценам. Лимитный задаёт цену или лучше, но может не исполниться. "
            "Стоп-ордер активируется при достижении заданного уровня. Стоп-рыночный после срабатывания становится рыночным.",
            "При цене $100 лимитная покупка по $98 ждёт предложения по $98 или ниже. Стоп-рыночная продажа "
            "с уровнем $95 при резком падении может исполниться, например, по $93.",
            (
                Question("Что задаёт лимитная покупка по $98?", ("Цену $98 или ниже, если ордер исполнится", "Гарантию покупки", "Покупку по $100"),
                         "Лимит ограничивает цену покупки, но не обещает, что по этой цене найдётся достаточно продавцов."),
                Question("Что означает уровень $95 для стоп-рыночной продажи?", ("Гарантию продажи по $95", "Предел убытка", "Уровень активации ордера"),
                         "При срабатывании отправляется рыночный ордер. Из-за скачка цены или нехватки ликвидности исполнение возможно хуже $95."),
            ),
        ),
        "uk": LessonText(
            "Ринкові, лімітні та стоп-ордери",
            "Ринковий ордер виконується за доступними цінами. Лімітний задає ціну або кращу, але може не виконатися. "
            "Стоп-ордер активується на заданому рівні. Стоп-ринковий після спрацювання стає ринковим.",
            "За ціни $100 лімітна купівля за $98 чекає на пропозицію за $98 або нижче. Стоп-ринковий продаж "
            "із рівнем $95 у разі різкого падіння може виконатися, наприклад, за $93.",
            (
                Question("Що задає лімітна купівля за $98?", ("Ціну $98 або нижче, якщо ордер виконається", "Гарантію купівлі", "Купівлю за $100"),
                         "Ліміт обмежує ціну купівлі, але не обіцяє, що за цією ціною знайдеться достатньо продавців."),
                Question("Що означає рівень $95 для стоп-ринкового продажу?", ("Гарантію продажу за $95", "Межу збитку", "Рівень активації ордера"),
                         "Після спрацювання надсилається ринковий ордер. Через стрибок ціни або брак ліквідності виконання можливе гірше за $95."),
            ),
        ),
        "en": LessonText(
            "Market, limit and stop orders",
            "A market order uses available prices. A limit order specifies a price or better, and it might not fill. "
            "A stop order activates at a trigger level. A stop-market order becomes a market order once triggered.",
            "At $100, a $98 limit buy waits for offers at $98 or less. A stop-market sell triggered at $95 could fill at $93 in a sharp drop.",
            (
                Question("What does a $98 limit buy specify?", ("$98 or less if it fills", "A guaranteed purchase", "A buy at $100"),
                         "The limit caps the purchase price. There may not be enough sellers at that price."),
                Question("What does $95 mean on a stop-market sell?", ("A guaranteed fill at $95", "A fixed maximum loss", "The trigger level"),
                         "The trigger submits a market order. A price gap or limited liquidity can lead to a worse fill than $95."),
            ),
        ),
    }),
    "trade_margin": Lesson((2, 1), {
        "ru": LessonText(
            "Плечо, маржа и ликвидация",
            "Плечо позволяет открыть позицию, номинал которой больше внесённых средств. Маржа — обеспечение позиции. "
            "Если обеспечение с учётом результата сделки падает ниже требований площадки, позицию могут принудительно сократить или закрыть.",
            "При $100 маржи и плече 5× условный номинал равен $500. Движение на 5% против позиции даёт "
            "убыток $25 до издержек, то есть 25% от начальной маржи.",
            (
                Question("Какое изменение даёт 5% от номинала $500?", ("$5", "$100", "$25"),
                         "Результат считается от номинала: $500 × 5% = $25. Это может быть как прибыль, так и убыток."),
                Question("Что может привести к ликвидации?", ("Сам рост объёма рынка", "Недостаток обеспечения по правилам площадки", "Любой оплаченный funding"),
                         "Для удержания позиции нужна поддерживающая маржа. При её нехватке площадка может сократить или закрыть позицию."),
            ),
        ),
        "uk": LessonText(
            "Кредитне плече, маржа та ліквідація",
            "Кредитне плече дає змогу відкрити позицію, номінал якої більший за внесені кошти. Маржа — забезпечення позиції. "
            "Якщо забезпечення з урахуванням результату угоди падає нижче вимог платформи, позицію можуть примусово скоротити або закрити.",
            "За $100 маржі та плеча 5× умовний номінал дорівнює $500. Рух на 5% проти позиції дає збиток $25 до витрат, "
            "тобто 25% початкової маржі.",
            (
                Question("Яку зміну дають 5% від номіналу $500?", ("$5", "$100", "$25"),
                         "Результат розраховують від номіналу: $500 × 5% = $25. Це може бути як прибуток, так і збиток."),
                Question("Що може спричинити ліквідацію?", ("Саме зростання обсягу ринку", "Брак забезпечення за правилами платформи", "Будь-який сплачений funding"),
                         "Для утримання позиції потрібна підтримувальна маржа. За її нестачі платформа може скоротити або закрити позицію."),
            ),
        ),
        "en": LessonText(
            "Leverage, margin and liquidation",
            "Leverage gives you exposure larger than the funds you put up. Margin is collateral for the position. "
            "If the remaining collateral falls below the venue’s requirements, the venue may reduce or close the position.",
            "With $100 in margin and 5× leverage, the hypothetical position is worth $500. A 5% adverse move "
            "means a $25 loss before costs, or 25% of the initial margin.",
            (
                Question("How much is a 5% move on a $500 position?", ("$5", "$100", "$25"),
                         "The move applies to the position value: $500 × 5% = $25. It may be a gain or a loss."),
                Question("What can trigger liquidation?", ("Higher market volume alone", "Insufficient collateral under venue rules", "Any funding payment"),
                         "An open position requires maintenance margin. The venue can reduce or close the position if collateral falls short."),
            ),
        ),
    }),
    "trade_funding": Lesson((0, 1), {
        "ru": LessonText(
            "Funding rate: кто кому платит",
            "Funding — периодический платёж между держателями лонгов и шортов по бессрочному контракту. "
            "При положительной ставке лонги платят шортам, при отрицательной — наоборот. "
            "Расчёт зависит от площадки. Разницы между спотом и фьючерсом самой по себе недостаточно, чтобы определить знак.",
            "Для условной позиции на $1000 ставка +0,01% за период означает платёж $0,10 от лонга шорту. "
            "При −0,01% те же $0,10 идут от шорта лонгу.",
            (
                Question("Кто платит при ставке −0,01%?", ("Шорты платят лонгам", "Лонги платят шортам", "Платежа нет"),
                         "Отрицательная ставка означает платёж от шортов лонгам. При положительной ставке направление обратное."),
                Question("Фьючерс дороже спота. Что ещё нужно узнать?", ("Ничего, ставка точно положительная", "Фактическую ставку или формулу площадки", "Только размер позиции"),
                         "Площадки используют разные формулы, периоды и поправки. Из одной разницы цен знак ставки в общем случае не следует."),
            ),
        ),
        "uk": LessonText(
            "Funding rate: хто кому платить",
            "Funding — періодичний платіж між власниками лонгів і шортів за безстроковим контрактом. "
            "За додатної ставки лонги платять шортам, за від’ємної — навпаки. "
            "Розрахунок залежить від платформи. Самої різниці між спотом і ф’ючерсом недостатньо, щоб визначити знак.",
            "Для умовної позиції на $1000 ставка +0,01% за період означає платіж $0,10 від лонга шорту. "
            "За −0,01% ті самі $0,10 ідуть від шорту лонгу.",
            (
                Question("Хто платить за ставки −0,01%?", ("Шорти платять лонгам", "Лонги платять шортам", "Платежу немає"),
                         "Від’ємна ставка означає платіж від шортів лонгам. За додатної ставки напрямок протилежний."),
                Question("Ф’ючерс дорожчий за спот. Що ще треба дізнатися?", ("Нічого, ставка точно додатна", "Фактичну ставку або формулу платформи", "Лише розмір позиції"),
                         "Платформи застосовують різні формули, періоди й поправки. Самої різниці цін загалом недостатньо, щоб визначити знак ставки."),
            ),
        ),
        "en": LessonText(
            "Funding rates: who pays whom",
            "Funding is a periodic payment between long and short perpetual positions. When the rate is positive, longs pay shorts. "
            "When it is negative, shorts pay longs. Calculation rules vary by venue, so the spot–futures spread alone cannot establish the sign.",
            "On a hypothetical $1,000 position, +0.01% funding for one period means the long pays the short $0.10. "
            "At −0.01%, the short pays the long $0.10 instead.",
            (
                Question("Who pays at a −0.01% rate?", ("Shorts pay longs", "Longs pay shorts", "There is no payment"),
                         "Negative funding flows from shorts to longs. Positive funding goes in the opposite direction."),
                Question("The futures price is above spot. What else do you need?", ("Nothing, funding must be positive", "The actual rate or venue formula", "Only the position size"),
                         "Venues use different formulas, periods and adjustments. One price spread does not determine the sign in general."),
            ),
        ),
    }),
    "trade_risk": Lesson((2, 0), {
        "ru": LessonText(
            "Управление риском и размер позиции",
            "Риск зависит от количества единиц, расстояния до стопа и издержек. Стоп-лосс задаёт уровень срабатывания, "
            "но при проскальзывании убыток может быть больше. Сравнивай возможный убыток с потенциальной прибылью, учитывая комиссии.",
            "Условный пример: 2 монеты по $100, стоп $95, цель $110. При исполнении по этим ценам до комиссий "
            "риск $10, потенциальная прибыль $20. Если комиссии в каждом сценарии равны $2, сравнение будет $12 к $18 (1:1,5).",
            (
                Question("Что будет с расчётным риском, если удвоить количество при том же стопе?", ("Он исчезнет", "Он не изменится", "Он удвоится до издержек"),
                         "До издержек риск равен расстоянию до стопа, умноженному на количество. Фактический риск зависит и от исполнения."),
                Question("Что означает 1:1,5 в примере?", ("$12 риска сопоставлены с $18 потенциальной прибыли", "Прибыль гарантирована", "Убыток не может превысить $12"),
                         "$12 и $18 — оценки для заданных цен и комиссий. Достижение цели и исполнение стопа по заданной цене не гарантированы."),
            ),
        ),
        "uk": LessonText(
            "Управління ризиком і розмір позиції",
            "Ризик залежить від кількості одиниць, відстані до стопа та витрат. Стоп-лос задає рівень спрацювання, "
            "але через прослизання збиток може бути більшим. Порівнюй можливий збиток із потенційним прибутком, враховуючи комісії.",
            "Умовний приклад: 2 монети по $100, стоп $95, ціль $110. За виконання за цими цінами до комісій "
            "ризик $10, потенційний прибуток $20. Якщо комісії в кожному сценарії дорівнюють $2, порівняння буде $12 до $18 (1:1,5).",
            (
                Question("Що станеться з розрахунковим ризиком, якщо подвоїти кількість за того самого стопа?", ("Він зникне", "Він не зміниться", "Він подвоїться до витрат"),
                         "До витрат ризик дорівнює відстані до стопа, помноженій на кількість. Фактичний ризик залежить і від виконання."),
                Question("Що означає 1:1,5 у прикладі?", ("$12 ризику проти $18 потенційного прибутку", "Прибуток гарантовано", "Збиток не може перевищити $12"),
                         "$12 і $18 — оцінки для заданих цін і комісій. Досягнення цілі й виконання стопа за заданою ціною не гарантовані."),
            ),
        ),
        "en": LessonText(
            "Risk management and position sizing",
            "Risk depends on position size, distance to the stop and costs. A stop-loss sets a trigger level, "
            "but slippage can increase the loss. Compare the estimated loss with the potential gain after fees.",
            "Hypothetical example: 2 coins at $100, a $95 stop and a $110 target. At those execution prices, "
            "the risk is $10 and the potential gain $20 before fees. With $2 in fees in either case, the comparison is $12 to $18 (1:1.5).",
            (
                Question("What happens to estimated risk if you double size with the same stop?", ("It disappears", "It stays the same", "It doubles before costs"),
                         "Before costs, the estimate is the distance to the stop multiplied by the quantity. Actual risk also depends on execution."),
                Question("What does 1:1.5 mean in the example?", ("$12 of risk versus $18 of potential gain", "Profit is guaranteed", "Loss is capped at $12"),
                         "$12 and $18 are estimates at the stated prices and fees. Neither reaching the target nor filling at the stop price is guaranteed."),
            ),
        ),
    }),
}
