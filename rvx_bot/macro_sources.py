import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo


EASTERN = ZoneInfo("America/New_York")
KYIV = ZoneInfo("Europe/Kyiv")
BLS_ICS = "https://www.bls.gov/schedule/news_release/bls.ics"
BLS_MONTH = "https://www.bls.gov/schedule/{year}/{month:02d}_sched.htm"
BEA_SCHEDULE = "https://www.bea.gov/news/schedule"
FED_CALENDAR = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
MONTHS = "January February March April May June July August September October November December".split()
MONTH_ALIASES = {month[:3]: month for month in MONTHS}
MONTH = r"(?:" + "|".join(MONTHS) + r")"
BLS_SERIES = {
    "Consumer Price Index": "cpi", "Producer Price Index": "ppi",
    "Employment Situation": "jobs", "Job Openings and Labor Turnover Survey": "jolts",
}
BLS_PAGES = {"cpi": "cpi", "ppi": "ppi", "jobs": "empsit", "jolts": "jolts"}
CANCELLED = re.compile(r"\b(cancel(?:l)?ed|postponed)\b", re.IGNORECASE)
MONTH_DAY = re.compile(rf"({MONTH})\s+(\d{{1,2}})")
CLOCK = re.compile(r"\b(1[0-2]|0?[1-9]):([0-5][0-9])\s*([AP]M)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Period:
    year: int
    month: int | None = None
    quarter: int | None = None
    annual: bool = False


@dataclass(frozen=True)
class Release:
    kind: str
    day: date  # Published Eastern calendar date, also used when time is unknown.
    at: datetime | None
    url: str
    period: Period | None = None
    meeting_start: date | None = None


@dataclass
class Node:
    tag: str
    attrs: dict[str, str]
    children: list["Node | str"] = field(default_factory=list)

    def find(self, *, tag: str = "", cls: str = "", element_id: str = ""):
        for child in self.children:
            if isinstance(child, Node):
                if (
                    (not tag or child.tag == tag)
                    and (not cls or cls in child.attrs.get("class", "").split())
                    and (not element_id or child.attrs.get("id") == element_id)
                ):
                    yield child
                yield from child.find(tag=tag, cls=cls, element_id=element_id)

    def text(self) -> str:
        return " ".join(
            part for child in self.children
            for part in (child.text() if isinstance(child, Node) else " ".join(child.split()),)
            if part
        )


class _Document(HTMLParser):
    _void = frozenset("area base br col embed hr img input link meta param source track wbr".split())

    def __init__(self, content: str):
        super().__init__()
        self.root = Node("", {})
        self._parents = [self.root]
        self.feed(content)
        self.close()

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {key: value or "" for key, value in attrs})
        self._parents[-1].children.append(node)
        if tag not in self._void:
            self._parents.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self._void:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self._parents) - 1, 0, -1):
            if self._parents[index].tag == tag:
                del self._parents[index:]
                break

    def handle_data(self, data):
        if self._parents[-1].tag not in {"script", "style"} and data.strip():
            self._parents[-1].children.append(data)


def _published_date(label: str, year: int) -> date:
    match = MONTH_DAY.fullmatch(label)
    if match is None:
        raise ValueError("Invalid release date")
    month, day = match.groups()
    return date(year, MONTHS.index(month) + 1, int(day))


def _time_on(day: date, label: str) -> datetime | None:
    match = CLOCK.search(label)
    if match is None:
        return None
    hour, minute, meridiem = match.groups()
    hour = int(hour) % 12 + (12 if meridiem.upper() == "PM" else 0)
    return datetime.combine(day, time(hour, int(minute)), EASTERN)


def _period(label: str) -> Period | None:
    quarter = re.search(r"\b([1-4])(?:st|nd|rd|th) Quarter( and Year)? (20\d{2})\b", label)
    if quarter:
        return Period(int(quarter[3]), quarter=int(quarter[1]), annual=bool(quarter[2]))
    month = re.search(rf"\b({MONTH}) (20\d{{2}})\b", label)
    return Period(int(month[2]), month=MONTHS.index(month[1]) + 1) if month else None


def _bls_kind(summary: str) -> str | None:
    for name, kind in BLS_SERIES.items():
        if summary == name or summary.startswith((name + " ", name + ",", name + ":")):
            return kind
    return None


def _bls_link(kind: str) -> str:
    return f"https://www.bls.gov/schedule/news_release/{BLS_PAGES[kind]}.htm"


def _ics_date(key: str, value: str) -> tuple[date, datetime | None]:
    if re.fullmatch(r"[0-9]{8}", value):
        return date(int(value[:4]), int(value[4:6]), int(value[6:])), None
    local = datetime.strptime(value.removesuffix("Z"), "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        at = local.replace(tzinfo=timezone.utc).astimezone(EASTERN)
    else:
        tzids = [part[5:].strip('"') for part in key.split(";")[1:] if part.startswith("TZID=")]
        if tzids and tzids[0] not in {"US-Eastern", "US/Eastern", "America/New_York"}:
            raise ValueError("Unsupported BLS timezone")
        at = local.replace(tzinfo=EASTERN)
    return at.date(), at


def parse_bls_ics(content: str) -> tuple[list[Release], date]:
    # Unfold iCalendar continuation lines before reading VEVENT properties.
    lines = re.sub(r"\r?\n[ \t]", "", content).splitlines()
    if not lines or lines[0].lstrip("\ufeff") != "BEGIN:VCALENDAR" or "END:VCALENDAR" not in lines:
        raise ValueError("Invalid BLS calendar")
    revisions = {}
    fields = None
    latest = None
    for line in lines:
        if line == "BEGIN:VEVENT":
            fields = {}
        elif fields is not None and line == "END:VEVENT":
            key, value = fields.get("DTSTART", ("", ""))
            day, at = _ics_date(key, value) if value else (None, None)
            if day is not None:
                latest = day if latest is None else max(day, latest)
            summary = fields.get("SUMMARY", ("", ""))[1].replace(r"\,", ",")
            kind = _bls_kind(summary)
            uid = fields.get("UID", ("", ""))[1]
            state = fields.get("STATUS", ("", ""))[1]
            cancelled = state == "CANCELLED" or bool(CANCELLED.search(summary))
            if uid or (kind and day):
                revision = (int(fields.get("SEQUENCE", ("", "0"))[1]), fields.get("DTSTAMP", ("", ""))[1])
                identity = uid or (kind, day)
                entry = Release(kind, day, at, _bls_link(kind), _period(summary)) if kind and day and not cancelled else None
                previous = revisions.get(identity)
                if previous is None or revision > previous[0] or (revision == previous[0] and (cancelled or not previous[1])):
                    revisions[identity] = (revision, cancelled, entry)
            fields = None
        elif fields is not None:
            key, separator, value = line.partition(":")
            if separator:
                fields[key.split(";", 1)[0]] = (key, value)
    if latest is None:
        raise ValueError("BLS calendar has no dated entries")
    return [entry for _, _, entry in revisions.values() if entry is not None], latest


def parse_bls_month(content: str, year: int, month: int) -> list[Release]:
    root = _Document(content).root
    month_label = f"{MONTHS[month - 1]} {year}"
    table = next(root.find(tag="table", cls="release-calendar"), None)
    if table is None or not any(heading.text() == month_label for heading in root.find(tag="h1")):
        raise ValueError("Unexpected BLS month")
    releases = []
    for cell in table.find(tag="td"):
        day_node = next(cell.find(tag="p", cls="day"), None)
        if day_node is None or "other-month" in cell.attrs.get("class", "").split():
            continue
        day = date(year, month, int(day_node.text()))
        for paragraph in cell.find(tag="p"):
            title = next(paragraph.find(tag="strong"), None)
            label = paragraph.text()
            kind = _bls_kind(title.text()) if title is not None else None
            if kind and not CANCELLED.search(label):
                releases.append(Release(kind, day, _time_on(day, label), _bls_link(kind), _period(label)))
    return releases


def _official_bea_link(base: str, href: str) -> str | None:
    target = urlsplit(urljoin(base, href))
    if target.scheme == "https" and target.netloc == "www.bea.gov" and target.path.startswith("/news/"):
        return target.geturl()
    return None


def parse_bea(content: str, url: str) -> tuple[dict[int, list[Release]], dict[int, str], int | None]:
    root = _Document(content).root
    years = {}
    schedules = {}
    for link in root.find(tag="a"):
        match = re.fullmatch(r"(20\d{2}) Schedule", link.text(), flags=re.IGNORECASE)
        target = _official_bea_link(url, link.attrs.get("href", ""))
        if match and target and re.fullmatch(r"/news/schedule(?:/[a-z0-9-]+)?", urlsplit(target).path):
            schedules[int(match[1])] = target
    handoff = None
    for paragraph in root.find(tag="p"):
        notice = re.fullmatch(r"See the (20\d{2}) schedule for upcoming releases\.", paragraph.text(), re.IGNORECASE)
        if notice:
            year = int(notice[1])
            if any(
                link.text().casefold() == f"{year} schedule"
                and _official_bea_link(url, link.attrs.get("href", "")) == schedules.get(year)
                for link in paragraph.find(tag="a")
            ) and year in schedules:
                handoff = year
    for table in root.find(tag="table", element_id="release-schedule-table"):
        year_labels = [match[1] for heading in table.find(tag="th") if (match := re.fullmatch(r"Year (20\d{2})", heading.text()))]
        if len(year_labels) != 1:
            raise ValueError("Missing BEA schedule year")
        year = int(year_labels[0])
        releases = years.setdefault(year, [])
        for row in table.find(tag="tr"):
            title = next(row.find(tag="td", cls="release-title"), None)
            if title is None or CANCELLED.search(row.text()):
                continue
            label = title.text()
            if label.startswith("Personal Income and Outlays,"):
                kind = "pce"
            elif match := re.match(r"^(?:GDP|Gross Domestic Product) \((Advance|Second|Third) Estimate\)", label):
                kind = {"Advance": "gdp1", "Second": "gdp2", "Third": "gdp3"}[match[1]]
            else:
                continue
            day_cell = next(row.find(tag="td", cls="scheduled-date"), None)
            day_node = next(day_cell.find(cls="release-date"), None) if day_cell else None
            if day_node is None:
                raise ValueError("Missing BEA release date")
            day = _published_date(day_node.text(), year)
            link = next((target for node in row.find(tag="a")
                         if (target := _official_bea_link(url, node.attrs.get("href", "")))), url)
            releases.append(Release(kind, day, _time_on(day, day_cell.text()), link, _period(label)))
        if not releases:
            del years[year]
    if not years and not schedules:
        raise ValueError("No BEA release schedule")
    return years, schedules, handoff


def parse_fed(content: str) -> tuple[list[Release], set[int]]:
    root = _Document(content).root
    releases = []
    years = set()
    for panel in root.find(cls="panel"):
        heading = next(panel.find(cls="panel-heading"), None)
        match = re.fullmatch(r"(20\d{2}) FOMC Meetings", heading.text()) if heading is not None else None
        if match is None:
            continue
        year = int(match[1])
        meetings = list(panel.find(cls="fomc-meeting"))
        if not meetings:
            continue
        years.add(year)
        for row in meetings:
            if "strategy meeting" in row.text().casefold() or CANCELLED.search(row.text()):
                continue
            month = next(row.find(cls="fomc-meeting__month"), None)
            days = next(row.find(cls="fomc-meeting__date"), None)
            if month is None or days is None:
                raise ValueError("Invalid Fed meeting")
            if "notation vote" in days.text().casefold():
                continue
            parts = re.fullmatch(r"(\d{1,2})(?:[-–](\d{1,2}))?\*?", days.text())
            first_month, _, last_month = month.text().partition("/")
            if parts is None:
                raise ValueError("Unrecognized Fed meeting dates")
            first_month, last_month = first_month.strip(), (last_month or first_month).strip()
            first = _published_date(f"{MONTH_ALIASES.get(first_month, first_month)} {parts[1]}", year)
            last = _published_date(f"{MONTH_ALIASES.get(last_month, last_month)} {parts[2] or parts[1]}", year)
            # Fed revision: https://www.federalreserve.gov/newsevents/pressreleases/monetary20261112a.htm
            if (first, last) == (date(2027, 10, 26), date(2027, 10, 27)):
                continue
            releases.append(Release("fomc", last, None, FED_CALENDAR, meeting_start=first))
    if not years:
        raise ValueError("No FOMC calendar")
    for paragraph in root.find(tag="p"):
        note = re.search(rf"A two-day meeting is scheduled for ({MONTH}) (\d{{1,2}})[-–](\d{{1,2}}), (20\d{{2}})", paragraph.text())
        if note and int(note[4]) not in years:
            year = int(note[4])
            first = _published_date(f"{note[1]} {note[2]}", year)
            last = _published_date(f"{note[1]} {note[3]}", year)
            releases.append(Release("fomc", last, None, FED_CALENDAR, meeting_start=first))
    return releases, years


def horizon(today: date) -> date:
    # A day's margin covers the moving 30-day window between 12-hour refreshes.
    return today + timedelta(days=31)
