"""Parse Southwest duty text using the local times and zones printed on each leg."""

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone


@dataclass(frozen=True)
class Leg:
    number: str
    origin: str
    destination: str
    departure: datetime
    arrival: datetime
    departure_zone: str
    arrival_zone: str


# A printed CST is always UTC-6, even on a day when some airports observe CDT.
_OFFSETS = {
    "HST": -10,
    "HDT": -9,
    "AKST": -9,
    "AKDT": -8,
    "PST": -8,
    "PDT": -7,
    "MST": -7,
    "MDT": -6,
    "CST": -6,
    "CDT": -5,
    "EST": -5,
    "EDT": -4,
    "AST": -4,
    "ADT": -3,
    "UTC": 0,
    "GMT": 0,
}
_ZONES = {
    name: timezone(timedelta(hours=offset), name) for name, offset in _OFFSETS.items()
}
_MONTHS = [
    "JAN",
    "FEB",
    "MAR",
    "APR",
    "MAY",
    "JUN",
    "JUL",
    "AUG",
    "SEP",
    "OCT",
    "NOV",
    "DEC",
]
_CLOCK = r"(?:[01]?[0-9]|2[0-3]):[0-5][0-9]"
_ZONE = "|".join(_ZONES)
# A flattened calendar description may have no line breaks. Avoid interpreting
# JAN 10:30 (Jackson, MS) as a date, or a flight like 2048 as a header year.
_TOKEN = re.compile(
    rf"""
    \b(?:
        (?P<month>{"|".join(_MONTHS)})\s+(?P<day>[0-9]{{1,2}})(?![0-9:])
        (?:,?\s+(?P<year>(?:19|20)[0-9]{{2}})(?!\s+[A-Z]{{3}}\s+{_CLOCK}))?
      | REPORT\s*:?\s*(?P<report>{_CLOCK})\s*(?P<report_zone>{_ZONE})
      | (?:(?:SWA|WN)\s*)?(?P<number>[0-9]{{1,4}})\s+
        (?P<origin>[A-Z]{{3}})\s+(?P<departure>{_CLOCK})\s*(?P<departure_zone>{_ZONE})\s+
        (?P<destination>[A-Z]{{3}})\s+(?P<arrival>{_CLOCK})\s*(?P<arrival_zone>{_ZONE})
    )\b
    """,
    re.VERBOSE,
)


def _header_date(match: re.Match, anchor: date) -> date | None:
    month = _MONTHS.index(match["month"]) + 1
    day = int(match["day"])
    years = (
        [int(match["year"])]
        if match["year"]
        else [anchor.year - 1, anchor.year, anchor.year + 1]
    )
    candidates = []
    for year in years:
        try:
            candidates.append(date(year, month, day))
        except ValueError:
            continue
    return min(candidates, key=lambda value: abs(value - anchor), default=None)


def _timestamp(day: date, clock: str, zone: str, after: datetime | None) -> datetime:
    hour, minute = map(int, clock.split(":"))
    tz = _ZONES[zone]
    if after:
        day = max(day, after.astimezone(tz).date())
    value = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)
    if after and value < after:
        value += timedelta(days=1)
    return value


def parse_schedule(text: str, anchor: date) -> list[Leg]:
    """Read one event in duty order, anchored to its calendar-local start date.

    Month/day headings reset the duty date. Between headings, report and
    previous arrival times establish the earliest possible next departure.
    """
    day = anchor
    previous = None
    legs = []
    for match in _TOKEN.finditer(text.upper()):
        if match["month"]:
            day = _header_date(match, anchor)
            previous = None
            continue
        if day is None:
            continue  # Invalid date heading. Resume at the next valid heading.
        if match["report"]:
            previous = _timestamp(day, match["report"], match["report_zone"], previous)
            continue

        departure = _timestamp(
            day, match["departure"], match["departure_zone"], previous
        )
        arrival_zone = match["arrival_zone"]
        arrival_day = departure.astimezone(_ZONES[arrival_zone]).date()
        arrival = _timestamp(arrival_day, match["arrival"], arrival_zone, departure)
        if arrival == departure:
            continue
        legs.append(
            Leg(
                match["number"],
                match["origin"],
                match["destination"],
                departure,
                arrival,
                match["departure_zone"],
                arrival_zone,
            )
        )
        previous = arrival
    return legs
