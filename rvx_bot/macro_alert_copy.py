from dataclasses import dataclass


@dataclass(frozen=True)
class MacroAlertCopy:
    button: str
    intro: str
    active: str
    empty: str
    clear: str
    notification: str
    categories: tuple[str, ...]


MACRO_ALERT_COPY = {
    "ru": MacroAlertCopy(
        "🔔 Уведомления", "Выбери релизы. Напоминание приходит примерно за час, если время подтверждено.",
        "Подписки", "Нет подписок.", "Выключить все", "🔔 Скоро экономический релиз",
        ("CPI", "PPI", "NFP и безработица", "JOLTS", "ВВП", "PCE", "Решение ФРС"),
    ),
    "uk": MacroAlertCopy(
        "🔔 Сповіщення", "Вибери публікації. Нагадування надходить приблизно за годину, якщо час підтверджено.",
        "Підписки", "Підписок немає.", "Вимкнути всі", "🔔 Незабаром економічна публікація",
        ("CPI", "PPI", "NFP і безробіття", "JOLTS", "ВВП", "PCE", "Рішення ФРС"),
    ),
    "en": MacroAlertCopy(
        "🔔 Alerts", "Choose releases. A reminder arrives about an hour before a confirmed release time.",
        "Subscriptions", "No subscriptions.", "Turn all off", "🔔 Economic release coming up",
        ("CPI", "PPI", "NFP and unemployment", "JOLTS", "GDP", "PCE", "Fed rate decision"),
    ),
}
