from dataclasses import dataclass


@dataclass(frozen=True)
class Resource:
    name: str
    url: str
    descriptions: dict[str, str]


@dataclass(frozen=True)
class ResourceCategory:
    titles: dict[str, str]
    entries: tuple[Resource, ...]


RESOURCE_CATALOG = {
    "market": ResourceCategory(
        {"ru": "Рынок и аналитика", "uk": "Ринок та аналітика", "en": "Markets and analytics"},
        (
            Resource("CoinGecko", "https://www.coingecko.com/", {
                "ru": "Цены криптовалют, рыночная капитализация и объёмы торгов.",
                "uk": "Ціни криптовалют, ринкова капіталізація та обсяги торгів.",
                "en": "Cryptocurrency prices, market capitalization, and trading volumes.",
            }),
            Resource("DefiLlama", "https://defillama.com/", {
                "ru": "Стоимость активов в DeFi-протоколах (TVL), объёмы децентрализованных бирж и другие показатели DeFi.",
                "uk": "Вартість активів у DeFi-протоколах (TVL), обсяги децентралізованих бірж та інші показники DeFi.",
                "en": "Total value locked (TVL), decentralized exchange volumes, and other DeFi metrics.",
            }),
        ),
    ),
    "blockchain": ResourceCategory(
        {"ru": "Блокчейн", "uk": "Блокчейн", "en": "Blockchain"},
        (
            Resource("Mempool.space", "https://mempool.space/", {
                "ru": "Обозреватель Bitcoin: блоки, транзакции и комиссии сети.",
                "uk": "Оглядач Bitcoin: блоки, транзакції та комісії мережі.",
                "en": "A Bitcoin explorer for blocks, transactions, and network fees.",
            }),
            Resource("Etherscan", "https://etherscan.io/", {
                "ru": "Транзакции, адреса и токены Ethereum.",
                "uk": "Транзакції, адреси й токени Ethereum.",
                "en": "Ethereum transactions, addresses, and tokens.",
            }),
        ),
    ),
    "economy": ResourceCategory(
        {"ru": "Экономика и фондовый рынок", "uk": "Економіка та фондовий ринок", "en": "Economy and stock market"},
        (
            Resource("FRED", "https://fred.stlouisfed.org/", {
                "ru": "Макроэкономические данные, включая инфляцию, занятость и ВВП.",
                "uk": "Макроекономічні дані, зокрема інфляція, зайнятість і ВВП.",
                "en": "Macroeconomic data including inflation, employment, and GDP.",
            }),
            Resource("Federal Reserve (FOMC)", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm", {
                "ru": "Календарь заседаний ФРС США и публикации решений по ставкам.",
                "uk": "Календар засідань ФРС США та публікації рішень щодо ставок.",
                "en": "Federal Reserve meeting calendar and published interest rate decisions.",
            }),
            Resource("SEC EDGAR", "https://www.sec.gov/search-filings", {
                "ru": "Официальная отчётность компаний, поданная в Комиссию по ценным бумагам и биржам США.",
                "uk": "Офіційна звітність компаній, подана до Комісії з цінних паперів і бірж США.",
                "en": "Official company filings submitted to the U.S. Securities and Exchange Commission.",
            }),
        ),
    ),
    "learning": ResourceCategory(
        {"ru": "Обучение", "uk": "Навчання", "en": "Learning"},
        (
            Resource("Bitcoin.org", "https://bitcoin.org/en/how-it-works", {
                "ru": "Основы Bitcoin: как работают кошельки, транзакции и блоки.",
                "uk": "Основи Bitcoin: як працюють гаманці, транзакції та блоки.",
                "en": "Bitcoin basics: how wallets, transactions, and blocks work.",
            }),
            Resource("Ethereum.org", "https://ethereum.org/learn/", {
                "ru": "Основы Ethereum, кошельки и безопасность.",
                "uk": "Основи Ethereum, гаманці та безпека.",
                "en": "Ethereum basics, wallets, and security.",
            }),
        ),
    ),
}


RESOURCE_INTRO = {
    "ru": "Выбери категорию, чтобы открыть список ресурсов.",
    "uk": "Вибери категорію, щоб відкрити список ресурсів.",
    "en": "Choose a category to browse its resources.",
}
