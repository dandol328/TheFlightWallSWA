"""Convert an iCalendar download into scheduled legs, without doing network I/O."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import date, datetime, timedelta

import recurring_ical_events
from icalendar import Calendar, Event

from .schedule import Leg, parse_schedule


def _event_day(event: Event, now: datetime) -> date:
    start = event.decoded("DTSTART")
    if not isinstance(start, datetime):
        return start  # All-day events already carry a local calendar date.
    # Preserve an explicit TZID (including X-WR-TIMEZONE resolved by the
    # recurrence library). Convert bare UTC timestamps to the HA home zone.
    if start.tzinfo and not event["DTSTART"].params.get("TZID"):
        start = start.astimezone(now.tzinfo)
    return start.date()


def _occurrences(
    raw: bytes, begin: datetime, end: datetime
) -> Iterator[tuple[Event, date, timedelta]]:
    calendar = Calendar.from_ical(raw.removeprefix(b"\xef\xbb\xbf"))
    if calendar.name != "VCALENDAR":
        raise ValueError("Expected an iCalendar feed")
    if str(calendar.get("METHOD", "")).upper() == "CANCEL":
        return

    # Some cancelled occurrences have only RECURRENCE-ID. Keep these in the
    # expansion so they still suppress the corresponding series instances.
    for event in calendar.walk("VEVENT"):
        if "DTSTART" in event or str(event.get("STATUS", "")).upper() != "CANCELLED":
            continue
        if "RECURRENCE-ID" in event:
            event["DTSTART"] = event["RECURRENCE-ID"]
        else:
            calendar.subcomponents.remove(event)
    query = recurring_ical_events.of(calendar, keep_recurrence_attributes=True)
    # A recurring duty can contain literal dates in its description (e.g.
    # "Mon Dec 21"). Interpret those relative to the original duty, then
    # move the entire trip to each occurrence, preserving overnight legs.
    originals = {
        event.get("UID"): _event_day(event, begin)
        for event in calendar.walk("VEVENT")
        if "RRULE" in event or "RDATE" in event
    }
    for event in query.between(begin, end):
        if str(event.get("STATUS", "")).upper() == "CANCELLED":
            continue
        day = _event_day(event, begin)
        anchor = day
        if "RRULE" in event or "RDATE" in event:
            anchor = originals.get(event.get("UID"), day)
        yield event, anchor, day - anchor


def parse_calendar(raw: bytes, now: datetime) -> list[Leg]:
    """Return unique legs in departure order, including the last week of flights."""
    if now.utcoffset() is None:
        raise ValueError("Expected an aware Home Assistant time")
    return parse_range(raw, now - timedelta(days=7), now + timedelta(days=60))


def parse_range(raw: bytes, begin: datetime, end: datetime) -> list[Leg]:
    """Expand the requested date range, including duties that span midnight."""
    legs: set[Leg] = set()
    try:
        # A duty may start on a previous date, or be dated a day ahead
        # in the calendar's time zone. Filter the individual legs below.
        for event, anchor, offset in _occurrences(
            raw, begin - timedelta(days=7), end + timedelta(days=1)
        ):
            description = str(event.get("DESCRIPTION", ""))
            summary = str(event.get("SUMMARY", ""))
            # Avoid replaying a title leg repeated in the body as an overnight
            # departure. A title can also contain the date of the duty below it.
            if " ".join(summary.split()) in " ".join(description.split()):
                text = description
            else:
                text = f"{summary}\n{description}"
            for leg in parse_schedule(text, anchor):
                if offset:
                    leg = replace(
                        leg,
                        departure=leg.departure + offset,
                        arrival=leg.arrival + offset,
                    )
                if leg.arrival > begin and leg.departure < end:
                    legs.add(leg)
    except (ValueError, LookupError, TypeError, AttributeError, OverflowError):
        # Parser messages can contain a private calendar entry. Keep them out
        # of errors propagated to Home Assistant.
        raise ValueError("Could not parse the iCalendar feed") from None
    return sorted(
        legs,
        key=lambda leg: (
            leg.departure,
            leg.arrival,
            leg.number,
            leg.origin,
            leg.destination,
        ),
    )
