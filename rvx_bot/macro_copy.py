from dataclasses import dataclass


@dataclass(frozen=True)
class CalendarCopy:
    title: str
    seven: str
    thirty: str
    loading: str
    empty: str
    unknown_time: str
    period: str
    unknown_period: str
    meeting: str
    source: str
    updated: str
    stale: str
    partial: str
    unavailable: str
    tentative: str
    quarter: str
    full_year: str


CALENDAR_COPY = {
    "ru": CalendarCopy(
        "📅 Экономический календарь", "7 дней", "30 дней", "Загружаю расписание…",
        "В доступных расписаниях на этот период событий нет.", "время не объявлено",
        "Период", "не указан", "Заседание", "Официальный источник", "обновлено",
        "⚠️ старые данные", "частичный охват", "недоступен", "Даты ФРС предварительные.",
        "{quarter} кв. {year}", "и весь {year} год",
    ),
    "uk": CalendarCopy(
        "📅 Економічний календар", "7 днів", "30 днів", "Завантажую розклад…",
        "У доступних розкладах на цей період подій немає.", "час не оголошено",
        "Період", "не вказано", "Засідання", "Офіційне джерело", "оновлено",
        "⚠️ застарілі дані", "часткове охоплення", "недоступне", "Дати ФРС попередні.",
        "{quarter} кв. {year}", "і весь {year} рік",
    ),
    "en": CalendarCopy(
        "📅 Economic calendar", "7 days", "30 days", "Loading the schedule…",
        "No events in the available schedules for this period.", "time not announced",
        "Period", "unavailable", "Meeting", "Official source", "updated",
        "⚠️ stale data", "partial coverage", "unavailable", "Fed dates are tentative.",
        "Q{quarter} {year}", "and full year {year}",
    ),
}


EVENT_COPY = {
    "ru": {
        "cpi": ("CPI", "Показывает, как меняются цены потребительской корзины."),
        "ppi": ("PPI", "Показывает, как меняются отпускные цены производителей."),
        "jobs": ("Employment Situation — NFP и безработица", "Показывает, сколько рабочих мест добавилось вне сельского хозяйства и как меняется безработица."),
        "jolts": ("JOLTS", "Вакансии, найм и увольнения помогают понять, насколько высок спрос на работников."),
        "gdp1": ("ВВП — первая оценка", "Первая оценка того, как изменился объём производства в экономике."),
        "gdp2": ("ВВП — вторая оценка", "Уточняет изменение объёма производства по мере поступления данных."),
        "gdp3": ("ВВП — третья оценка", "Обновляет оценку роста экономики с более полными данными."),
        "pce": ("Доходы и расходы — PCE", "В релиз входит индекс PCE. ФРС отслеживает его, чтобы оценивать инфляцию."),
        "fomc": ("FOMC — решение по ставке", "Решение ФРС влияет на стоимость кредитов и условия финансирования."),
    },
    "uk": {
        "cpi": ("CPI", "Показує, як змінюються ціни споживчого кошика."),
        "ppi": ("PPI", "Показує, як змінюються ціни, за якими виробники продають продукцію."),
        "jobs": ("Employment Situation — NFP і безробіття", "Показує зміну зайнятості поза сільським господарством і рівень безробіття."),
        "jolts": ("JOLTS", "Вакансії, найм і звільнення допомагають оцінити попит на працівників."),
        "gdp1": ("ВВП — перша оцінка", "Перша оцінка того, як змінився обсяг виробництва в економіці."),
        "gdp2": ("ВВП — друга оцінка", "Уточнює зміну обсягу виробництва в міру надходження даних."),
        "gdp3": ("ВВП — третя оцінка", "Оновлює оцінку зростання економіки на основі повніших даних."),
        "pce": ("Доходи й витрати — PCE", "Випуск містить індекс PCE. ФРС стежить за ним, щоб оцінювати інфляцію."),
        "fomc": ("FOMC — рішення щодо ставки", "Рішення ФРС впливає на вартість кредитів та умови фінансування."),
    },
    "en": {
        "cpi": ("CPI", "Tracks changes in the price of a consumer basket."),
        "ppi": ("PPI", "Tracks changes in the prices producers receive."),
        "jobs": ("Employment Situation — NFP and unemployment", "Shows changes in nonfarm jobs and the unemployment rate."),
        "jolts": ("JOLTS", "Job openings, hiring and departures help show demand for workers."),
        "gdp1": ("GDP — advance estimate", "The first estimate of how the economy’s output changed."),
        "gdp2": ("GDP — second estimate", "Revises the change in economic output as more data becomes available."),
        "gdp3": ("GDP — third estimate", "Updates the growth estimate with more complete economic data."),
        "pce": ("Personal Income and Outlays — PCE", "Includes the PCE price index, an inflation measure the Fed follows."),
        "fomc": ("FOMC — rate decision", "The Fed’s decision affects borrowing costs and financing conditions."),
    },
}
