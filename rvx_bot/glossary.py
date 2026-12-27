from typing import NamedTuple


class TermCopy(NamedTuple):
    title: str
    definition: str
    example: str


def _term(
    ru: tuple[str, str, str], uk: tuple[str, str, str], en: tuple[str, str, str],
) -> dict[str, TermCopy]:
    return {"ru": TermCopy(*ru), "uk": TermCopy(*uk), "en": TermCopy(*en)}


CATEGORY_TITLES = {
    "crypto": {"ru": "Криптовалюты", "uk": "Криптовалюти", "en": "Cryptocurrency"},
    "trading": {"ru": "Трейдинг", "uk": "Трейдинг", "en": "Trading"},
    "stocks": {"ru": "Фондовый рынок", "uk": "Фондовий ринок", "en": "Stock market"},
    "macro": {"ru": "Макроэкономика", "uk": "Макроекономіка", "en": "Macroeconomics"},
}


TERMS = {
    "crypto": {
        "blockchain": _term(
            ("Блокчейн", "Общий журнал записей. Записи собираются в блоки, и каждый блок связан с предыдущим.",
             "Перевод в Bitcoin попадает в блок. Участники сети могут проверить эту запись."),
            ("Блокчейн", "Спільний журнал записів. Записи збираються в блоки, і кожен блок пов’язаний із попереднім.",
             "Переказ у Bitcoin потрапляє в блок. Учасники мережі можуть перевірити цей запис."),
            ("Blockchain", "A shared record book. Entries are grouped into blocks, each linked to the previous one.",
             "A Bitcoin transfer is recorded in a block. People on the network can verify the entry."),
        ),
        "seed": _term(
            ("Seed-фраза", "Набор слов для восстановления доступа к криптокошельку. Хранить его нужно в секрете.",
             "Если телефон сломался, seed-фраза позволяет восстановить кошелёк на другом устройстве."),
            ("Seed-фраза", "Набір слів для відновлення доступу до криптогаманця. Його потрібно тримати в таємниці.",
             "Якщо телефон зламався, seed-фраза дає змогу відновити гаманець на іншому пристрої."),
            ("Seed phrase", "A set of words that restores access to a crypto wallet. Keep it secret.",
             "If your phone breaks, the seed phrase lets you restore your wallet on another device."),
        ),
        "gas": _term(
            ("Газ", "Единица вычислительной работы в Ethereum. Комиссия зависит от потраченного газа и цены за его единицу.",
             "Обмен токенов через смарт-контракт обычно требует больше газа, чем простой перевод ETH."),
            ("Газ", "Одиниця обчислювальної роботи в Ethereum. Комісія залежить від витраченого газу й ціни за його одиницю.",
             "Обмін токенів через смартконтракт зазвичай потребує більше газу, ніж простий переказ ETH."),
            ("Gas", "A unit of computing work on Ethereum. The fee depends on gas used and the price per unit.",
             "Swapping tokens through a smart contract usually uses more gas than a simple ETH transfer."),
        ),
        "stablecoin": _term(
            ("Стейблкоин", "Токен, цена которого должна держаться рядом с ценой выбранного актива, например доллара.",
             "Долларовый стейблкоин стремится стоить $1, но на рынке может торговаться по $0,98."),
            ("Стейблкоїн", "Токен, ціна якого має триматися поблизу ціни обраного активу, наприклад долара.",
             "Доларовий стейблкоїн має коштувати близько $1, але на ринку може торгуватися по $0,98."),
            ("Stablecoin", "A token designed to track the price of a chosen asset, such as the US dollar.",
             "A dollar stablecoin targets $1 but might trade at $0.98."),
        ),
        "marketcap": _term(
            ("Рыночная капитализация", "Текущая цена монеты, умноженная на число монет в обращении.",
             "Если в обращении миллион монет и одна стоит $2, капитализация равна $2 млн."),
            ("Ринкова капіталізація", "Поточна ціна монети, помножена на кількість монет в обігу.",
             "Якщо в обігу мільйон монет і одна коштує $2, капіталізація дорівнює $2 млн."),
            ("Market capitalization", "The current coin price multiplied by the number of coins in circulation.",
             "With one million coins in circulation at $2 each, the market cap is $2 million."),
        ),
        "tvl": _term(
            ("TVL", "Денежная оценка активов, размещённых в протоколе децентрализованных финансов.",
             "Если в протокол внесли 10 ETH по $2 000, эти монеты добавляют к TVL $20 000."),
            ("TVL", "Грошова оцінка активів, розміщених у протоколі децентралізованих фінансів.",
             "Якщо до протоколу внесли 10 ETH по $2 000, ці монети додають до TVL $20 000."),
            ("TVL", "Total value locked is the value of assets deposited in a decentralized finance protocol.",
             "If 10 ETH worth $2,000 each are deposited, those coins add $20,000 to TVL."),
        ),
    },
    "trading": {
        "spot": _term(
            ("Спот", "Покупка или продажа самого актива по согласованной цене.",
             "Купив 0,01 BTC на споте, ты получаешь 0,01 BTC за вычетом комиссии, если она взимается в BTC."),
            ("Спот", "Купівля або продаж самого активу за узгодженою ціною.",
             "Купивши 0,01 BTC на споті, ти отримуєш 0,01 BTC за вирахуванням комісії, якщо її стягують у BTC."),
            ("Spot", "Buying or selling the asset itself at an agreed price.",
             "Buying 0.01 BTC on the spot market gives you 0.01 BTC, minus any fee charged in BTC."),
        ),
        "futures": _term(
            ("Фьючерсы", "Контракты, стоимость которых зависит от цены базового актива. У бессрочных фьючерсов нет даты истечения.",
             "Длинная позиция по фьючерсу на BTC может принести прибыль при росте цены контракта, даже если у тебя нет BTC."),
            ("Ф’ючерси", "Контракти, вартість яких залежить від ціни базового активу. Безстрокові ф’ючерси не мають дати завершення.",
             "Довга позиція за ф’ючерсом на BTC може принести прибуток, якщо ціна контракту зросте, навіть якщо ти не маєш BTC."),
            ("Futures", "Contracts whose value tracks an underlying asset. Perpetual futures have no expiry date.",
             "A long BTC futures position can gain value when the contract price rises, even if you own no BTC."),
        ),
        "funding": _term(
            ("Funding", "Периодический платёж между держателями длинных и коротких позиций по бессрочным фьючерсам.",
             "При положительной ставке лонги платят шортам. При отрицательной ставке шорты платят лонгам."),
            ("Funding", "Періодичний платіж між власниками довгих і коротких позицій за безстроковими ф’ючерсами.",
             "За додатної ставки лонги платять шортам. За від’ємної ставки шорти платять лонгам."),
            ("Funding", "A periodic payment between long and short position holders in perpetual futures.",
             "With positive funding, longs pay shorts. With negative funding, shorts pay longs."),
        ),
        "liquidation": _term(
            ("Ликвидация", "Принудительное закрытие позиции, когда оставшейся маржи не хватает для её поддержания.",
             "Если цена сильно упадёт против длинной позиции с плечом, биржа может закрыть её автоматически."),
            ("Ліквідація", "Примусове закриття позиції, коли залишку маржі не вистачає для її підтримання.",
             "Якщо ціна сильно впаде проти довгої позиції з плечем, біржа може закрити її автоматично."),
            ("Liquidation", "A forced close when the remaining margin is too low to keep a position open.",
             "A sharp price drop against a leveraged long position can cause the exchange to close it automatically."),
        ),
        "stop-loss": _term(
            ("Стоп-лосс", "Заявка на выход из позиции, которая активируется при достижении заданной цены.",
             "Стоп на $95 может сработать при падении, но фактическая цена продажи может оказаться ниже."),
            ("Стоп-лос", "Заявка на вихід із позиції, яка активується, коли ціна досягає заданого рівня.",
             "Стоп на $95 може спрацювати під час падіння, але фактична ціна продажу може бути нижчою."),
            ("Stop-loss", "An order to exit a position that triggers when the price reaches a specified level.",
             "A stop at $95 can trigger as the price falls, but the actual selling price may be lower."),
        ),
        "risk-reward": _term(
            ("Risk/Reward", "Соотношение возможного убытка и возможной прибыли по плану сделки.",
             "Если расчётный убыток $10, а потенциальная прибыль $20, соотношение риска к прибыли равно 1:2."),
            ("Risk/Reward", "Співвідношення можливого збитку й можливого прибутку за планом угоди.",
             "Якщо розрахунковий збиток $10, а потенційний прибуток $20, співвідношення ризику до прибутку дорівнює 1:2."),
            ("Risk/Reward", "The relationship between the potential loss and potential profit in a trade plan.",
             "A potential $10 loss and $20 gain give a risk-to-reward ratio of 1:2."),
        ),
    },
    "stocks": {
        "share": _term(
            ("Акция", "Ценная бумага, которая даёт её владельцу долю в компании.",
             "Если у компании 100 одинаковых акций и у тебя одна, твоя доля составляет 1%."),
            ("Акція", "Цінний папір, який дає його власнику частку в компанії.",
             "Якщо компанія має 100 однакових акцій і одна твоя, твоя частка становить 1%."),
            ("Share", "A security that represents a fraction of ownership in a company.",
             "If a company has 100 identical shares and you own one, your stake is 1%."),
        ),
        "dividends": _term(
            ("Дивиденды", "Выплаты акционерам, если компания решит их объявить.",
             "При выплате $2 на акцию владелец трёх акций получит $6 до налогов."),
            ("Дивіденди", "Виплати акціонерам, якщо компанія вирішить їх оголосити.",
             "За виплати $2 на акцію власник трьох акцій отримає $6 до сплати податків."),
            ("Dividends", "Payments to shareholders if the company decides to declare them.",
             "At $2 per share, an investor with three shares receives $6 before taxes."),
        ),
        "etf": _term(
            ("ETF", "Инвестиционный фонд, паи которого торгуются на бирже. Один фонд может держать много активов.",
             "ETF на широкий фондовый индекс даёт доступ к набору акций через покупку одного пая."),
            ("ETF", "Інвестиційний фонд, паї якого торгуються на біржі. Один фонд може тримати багато активів.",
             "ETF на широкий фондовий індекс дає доступ до набору акцій через купівлю одного паю."),
            ("ETF", "An investment fund whose shares trade on an exchange. One fund can hold many assets.",
             "Buying one share of a broad index ETF gives you exposure to a basket of stocks."),
        ),
        "index": _term(
            ("Индекс", "Расчётный показатель, который отражает движение группы активов по заданным правилам.",
             "Если большинство крупных компаний в индексе подорожало, индекс может вырасти, даже когда отдельные акции падают."),
            ("Індекс", "Розрахунковий показник, який відображає рух групи активів за заданими правилами.",
             "Коли більшість великих компаній в індексі дорожчає, індекс може зрости, навіть якщо окремі акції падають."),
            ("Index", "A measure that tracks a group of assets according to a defined set of rules.",
             "An index can rise 2% while some of its member stocks fall."),
        ),
        "bond": _term(
            ("Облигация", "Долговая ценная бумага. Эмитент обязуется вернуть основную сумму на оговорённых условиях и может платить купон.",
             "Облигация с номиналом $1 000 и годовым купоном 5% предусматривает $50 купона за год."),
            ("Облігація", "Борговий цінний папір. Емітент зобов’язується повернути основну суму на погоджених умовах і може сплачувати купон.",
             "Облігація з номіналом $1 000 і річним купоном 5% передбачає $50 купона за рік."),
            ("Bond", "A debt security. The issuer promises to repay principal under agreed terms and may pay a coupon.",
             "A bond with a $1,000 face value and 5% annual coupon pays $50 in coupon interest per year under its terms."),
        ),
        "pe": _term(
            ("P/E", "Цена акции, делённая на прибыль компании в расчёте на одну акцию.",
             "При цене $100 и годовой прибыли $5 на акцию P/E равен 20."),
            ("P/E", "Ціна акції, поділена на прибуток компанії в розрахунку на одну акцію.",
             "За ціни $100 і річного прибутку $5 на акцію P/E дорівнює 20."),
            ("P/E", "Share price divided by the company’s earnings per share.",
             "A share price of $100 and annual earnings of $5 per share give a P/E of 20."),
        ),
    },
    "macro": {
        "inflation": _term(
            ("Инфляция", "Рост общего уровня цен. Со временем на ту же сумму можно купить меньше.",
             "Если одна и та же корзина подорожала со $100 до $105 за год, её цена выросла на 5%."),
            ("Інфляція", "Зростання загального рівня цін. З часом на ту саму суму можна купити менше.",
             "Якщо той самий кошик подорожчав зі $100 до $105 за рік, його ціна зросла на 5%."),
            ("Inflation", "A rise in the overall price level. The same amount of money buys less over time.",
             "If the same basket goes from $100 to $105 in a year, its price rose by 5%."),
        ),
        "policy-rate": _term(
            ("Ключевая ставка", "Ставка центрального банка, которая влияет на стоимость денег и условия кредитования.",
             "Если центробанк повышает ставку, новые кредиты могут стать дороже. Изменение зависит и от условий банков."),
            ("Ключова ставка", "Ставка центрального банку, яка впливає на вартість грошей та умови кредитування.",
             "Якщо центробанк підвищує ставку, нові кредити можуть подорожчати. Зміна залежить і від умов банків."),
            ("Policy rate", "An interest rate set by a central bank that influences borrowing costs and lending conditions.",
             "If the central bank raises its rate, new loans may become more expensive. Lenders’ terms also matter."),
        ),
        "gdp": _term(
            ("ВВП", "Стоимость конечных товаров и услуг, произведённых внутри страны за определённый период.",
             "Цена буханки хлеба входит в ВВП. Муку, уже учтённую в цене хлеба, отдельно не прибавляют."),
            ("ВВП", "Вартість кінцевих товарів і послуг, вироблених усередині країни за певний період.",
             "Ціна буханця хліба входить до ВВП. Борошно, уже враховане в ціні хліба, окремо не додають."),
            ("GDP", "The value of final goods and services produced within a country over a specified period.",
             "A loaf of bread counts toward GDP. The flour used to make it is already included in its price."),
        ),
        "cpi": _term(
            ("CPI (индекс потребительских цен)", "Показатель того, как меняется цена типичной корзины потребительских товаров и услуг.",
             "Если CPI вырос со 100 до 103 за год, измеренные потребительские цены выросли на 3%."),
            ("CPI (індекс споживчих цін)", "Показник того, як змінюється ціна типового кошика споживчих товарів і послуг.",
             "Якщо CPI зріс зі 100 до 103 за рік, виміряні споживчі ціни зросли на 3%."),
            ("CPI (Consumer Price Index)", "A measure of changes in the price of a typical basket of consumer goods and services.",
             "If CPI rises from 100 to 103 in a year, measured consumer prices are up 3%."),
        ),
        "unemployment": _term(
            ("Безработица", "Уровень безработицы показывает, какая доля рабочей силы ищет работу и пока её не имеет.",
             "Если из 100 человек в рабочей силе пятеро без работы и ищут её, уровень безработицы составляет 5%."),
            ("Безробіття", "Рівень безробіття показує, яка частка робочої сили шукає роботу й поки її не має.",
             "Якщо зі 100 людей у робочій силі п’ятеро не мають роботи й шукають її, рівень безробіття становить 5%."),
            ("Unemployment", "The unemployment rate is the share of the labor force who are without a job and looking for one.",
             "If five out of 100 people in the labor force have no job and are looking for work, unemployment is 5%."),
        ),
        "bond-yield": _term(
            ("Доходность облигации", "Доход по облигации в процентах от цены покупки. Вид расчёта определяет, учитывается ли погашение.",
             "Купон $50 в год при цене $1 000 даёт 5% текущей доходности. При цене $900 она составляет примерно 5,56%."),
            ("Дохідність облігації", "Дохід за облігацією у відсотках від ціни купівлі. Вид розрахунку визначає, чи враховується погашення.",
             "Купон $50 на рік за ціни $1 000 дає 5% поточної дохідності. За ціни $900 вона становить приблизно 5,56%."),
            ("Bond yield", "A bond’s return as a percentage of the purchase price. Some yield measures also factor in repayment at maturity.",
             "A $50 annual coupon gives a 5% current yield at $1,000. At $900, the current yield is about 5.56%."),
        ),
    },
}
