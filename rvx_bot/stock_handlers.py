from dataclasses import dataclass
from decimal import Decimal
from html import escape

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from .handlers import back_row, end_calculator, private_menu_message, render_menu, user_language
from .locales import COPY, SECTION_LABELS
from .macro_copy import CALENDAR_COPY
from .market_handlers import format_updated
from .sec_edgar import CompanyReport
from .sec_filings import COMPANIES, REPORT_FORMS, Company, Filing


STOCK_PATTERN = r"^(?:menu:stocks|stocks:[A-Z]{1,5})$"


@dataclass(frozen=True)
class StockCopy:
    intro: str
    exchange: str
    unloaded: str
    missing: str
    unavailable: str
    partial: str
    stale: str
    received: str
    annual: str
    period: str
    original: str
    amendment: str
    revenue: str
    income: str
    recent: str


STOCK_COPY = {
    "ru": StockCopy(
        "Отчётность компаний SEC EDGAR. Текущих цен акций здесь нет.",
        "Биржа", "Данные SEC EDGAR пока недоступны.", "Нет данных",
        "SEC EDGAR временно недоступен.", "SEC EDGAR вернул неполные данные.",
        "⚠️ Обновление недоступно. Показаны сохранённые данные.", "Получено",
        "Последний финансовый год (USD)", "Период", "Исходный 10-K", "Исправление",
        "Выручка", "Чистая прибыль", "Последние отчёты",
    ),
    "uk": StockCopy(
        "Звітність компаній SEC EDGAR. Поточних цін акцій тут немає.",
        "Біржа", "Дані SEC EDGAR поки недоступні.", "Немає даних",
        "SEC EDGAR тимчасово недоступний.", "SEC EDGAR повернув неповні дані.",
        "⚠️ Оновлення недоступне. Показано збережені дані.", "Отримано",
        "Останній фінансовий рік (USD)", "Період", "Початковий 10-K", "Виправлення",
        "Виручка", "Чистий прибуток", "Останні звіти",
    ),
    "en": StockCopy(
        "Company filings from SEC EDGAR. Live share prices are unavailable here.",
        "Exchange", "SEC EDGAR data is not available yet.", "No data",
        "SEC EDGAR is temporarily unavailable.", "SEC EDGAR returned incomplete data.",
        "⚠️ Refresh unavailable. Showing cached data.", "Fetched",
        "Latest fiscal year (USD)", "Period", "Original 10-K", "Amendment",
        "Revenue", "Net income", "Latest filings",
    ),
}


def _money(value: Decimal | None, copy: StockCopy, language: str) -> str:
    if value is None:
        return copy.missing
    text = format(value, ",f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if language != "en":
        text = text.replace(",", " ").replace(".", ",")
    return text.replace("-", "−")


def _filing_link(filing: Filing) -> str:
    return f'<a href="{escape(filing.url)}">{filing.form}</a> · {filing.filed.isoformat()}'


def _card(company: Company, report: CompanyReport | None, language: str, *, configured: bool) -> str:
    copy = STOCK_COPY[language]
    title = f"<b>{escape(company.name)} · {company.ticker}</b>"
    lines = [title, f"{copy.exchange}: {company.exchange}", copy.intro]
    if report is None:
        lines.append(copy.unavailable if configured else copy.unloaded)
        return "\n\n".join(lines)
    if report.stale:
        lines.append(copy.stale)
    if report.partial:
        lines.append(copy.partial)
    lines.append(f"{copy.received}: {format_updated(report.received_at)}")
    annual = report.annual
    lines.append(f"<b>{copy.annual}</b>")
    if annual is not None:
        start = annual.start.isoformat() if annual.start is not None else "—"
        end = annual.original.period_end.isoformat()
        metadata = [f"{copy.period}: {start} → {end}", f"{copy.original}: {_filing_link(annual.original)}"]
        if annual.source != annual.original:
            metadata.append(f"{copy.amendment}: {_filing_link(annual.source)}")
        lines.append("\n".join(metadata))
    lines.append("\n".join((
        f"{copy.revenue}: {_money(annual.revenue if annual is not None else None, copy, language)}",
        f"{copy.income}: {_money(annual.income if annual is not None else None, copy, language)}",
    )))
    lines.append(f"<b>{copy.recent}</b>\n" + "\n".join(
        _filing_link(report.recent[form]) if form in report.recent else f"{form} · {copy.missing}"
        for form in REPORT_FORMS
    ))
    return "\n\n".join(lines)


async def stocks_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, *, selection: str | None = None,
) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None or not isinstance(query.data, str):
        return

    end_calculator(context)
    language = await user_language(query.from_user, context)
    copy = STOCK_COPY[language]
    action = selection or query.data
    if action == "menu:stocks":
        title = SECTION_LABELS[language]["stocks"]
        text = f"<b>📈 {title}</b>\n\n{copy.intro}"
        buttons = [InlineKeyboardButton(ticker, callback_data=f"stocks:{ticker}") for ticker in COMPANIES]
        rows = [buttons[index:index + 3] for index in range(0, len(buttons), 3)]
        rows.append([InlineKeyboardButton(CALENDAR_COPY[language].title, callback_data="macro:stocks:open")])
        rows.append(back_row(language))
    else:
        company = COMPANIES.get(action.removeprefix("stocks:"))
        if company is None:
            return
        service = context.bot_data.get("sec_reports")
        report = await service.company_report(company) if service is not None else None
        text = _card(company, report, language, configured=service is not None)
        rows = [[InlineKeyboardButton(COPY[language].back_button, callback_data="menu:stocks")]]
    await render_menu(query, message, text, InlineKeyboardMarkup(rows))
