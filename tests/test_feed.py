"""Exercise real iCalendar decoding and recurrence expansion."""

import unittest
from datetime import date, datetime
from zoneinfo import ZoneInfo

from custom_components.flightwall_swa.feed import parse_calendar

NOW = datetime(2026, 12, 21, 22, 0, tzinfo=ZoneInfo("America/Chicago"))
LEG = "802 MCI 18:05 CST SAT 20:05 CST"


def feed(*events: str, properties: str = "") -> bytes:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//iCal//EN"]
    if properties:
        lines.append(properties)
    for event in events:
        lines.extend(["BEGIN:VEVENT", event, "END:VEVENT"])
    lines.append("END:VCALENDAR")
    return ("\n".join(lines).replace("\n", "\r\n") + "\r\n").encode()


class FeedTests(unittest.TestCase):
    def test_icloud_folding_and_escaped_newlines(self):
        raw = feed(
            "UID:a\nDTSTART;VALUE=DATE:20261221\nSUMMARY:Mon Dec 21\n"
            "DESCRIPTION:Report 17:35 CST\\n802 MCI 18:05 CST   SAT 20:05 CST\\n"
            "3779 SAT 20:45 CST   HOU 21:45 CST\\n20\n 48 HOU 22:30 CST   ABQ "
            "23:55 MST\\nDuty 7:50 Block 5:25 Credit 6.20",
            properties="X-WR-CALNAME:Work\nX-WR-TIMEZONE:America/Chicago",
        )
        legs = parse_calendar(raw, NOW)
        self.assertEqual([leg.number for leg in legs], ["802", "3779", "2048"])
        self.assertEqual(legs[-1].arrival.isoformat(), "2026-12-21T23:55:00-07:00")

    def test_utc_uses_home_date_but_explicit_zone_is_preserved(self):
        raw = feed(
            f"UID:a\nDTSTART:20261222T003000Z\nSUMMARY:{LEG}",
            f"UID:b\nDTSTART;TZID=America/New_York:20261222T003000\nSUMMARY:{LEG}",
        )
        legs = parse_calendar(raw, NOW)
        self.assertEqual([leg.departure.day for leg in legs], [21, 22])

    def test_recurrence_exclusion_and_cancellation(self):
        raw = feed(
            f"UID:series\nDTSTART:20261221T170000\nSUMMARY:{LEG}\n"
            "RRULE:FREQ=DAILY;COUNT=4\nEXDATE:20261222T170000",
            "UID:series\nRECURRENCE-ID:20261223T170000\nSTATUS:CANCELLED",
            f"UID:other\nDTSTART:20261225T170000\nSTATUS:CANCELLED\nSUMMARY:{LEG}",
        )
        self.assertEqual(
            [leg.departure.day for leg in parse_calendar(raw, NOW)], [21, 24]
        )

    def test_dated_heading_repeats_with_the_series(self):
        raw = feed(
            f"UID:trip\nDTSTART;VALUE=DATE:20261221\nDESCRIPTION:Mon Dec 21\\n{LEG}\n"
            "RRULE:FREQ=WEEKLY;COUNT=2"
        )
        self.assertEqual(
            [leg.departure.day for leg in parse_calendar(raw, NOW)], [21, 28]
        )

    def test_sort_window_and_deduplication(self):
        raw = feed(
            f"UID:a\nDTSTART:20261222T170000\nSUMMARY:{LEG}\nDESCRIPTION:{LEG}",
            f"UID:b\nDTSTART:20261222T170000\nDESCRIPTION:{LEG}",
            f"UID:c\nDTSTART:20261215T170000\nSUMMARY:{LEG}",
            f"UID:d\nDTSTART:20261212T170000\nSUMMARY:{LEG}",
            f"UID:e\nDTSTART:20270301T170000\nSUMMARY:{LEG}",
            f"UID:f\nDTSTART:20261221T170000\nDESCRIPTION:Jan 1\\n{LEG}",
        )
        self.assertEqual(
            [leg.departure.date() for leg in parse_calendar(raw, NOW)],
            [date(2026, 12, 15), date(2026, 12, 22), date(2027, 1, 1)],
        )

    def test_valid_empty_or_unrelated_feed(self):
        self.assertEqual(parse_calendar(feed(), NOW), [])
        self.assertEqual(
            parse_calendar(feed("UID:x\nDTSTART:20261221T170000\nSUMMARY:Lunch"), NOW),
            [],
        )

    def test_malformed_feed(self):
        for raw in [
            b"",
            b"<html>Sign in</html>",
            b"BEGIN:VEVENT\nEND:VEVENT",
            feed("UID:oops"),
        ]:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_calendar(raw, NOW)
