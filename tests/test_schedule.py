"""Tests for parsing a calendar event independently of Home Assistant."""

import unittest
from datetime import date, timedelta

from custom_components.flightwall_swa.schedule import parse_schedule

SAMPLE = """Mon Dec 21
Report 17:35 CST
802 MCI 18:05 CST   SAT 20:05 CST
3779 SAT 20:45 CST   HOU 21:45 CST
2048 HOU 22:30 CST   ABQ 23:55 MST
Duty 7:50 Block 5:25 Credit 6.20"""
ANCHOR = date(2026, 12, 21)


class ScheduleTests(unittest.TestCase):
    def test_sample(self):
        legs = parse_schedule(SAMPLE, ANCHOR)
        self.assertEqual(
            [(leg.number, leg.origin, leg.destination) for leg in legs],
            [("802", "MCI", "SAT"), ("3779", "SAT", "HOU"), ("2048", "HOU", "ABQ")],
        )
        self.assertEqual(legs[0].departure.isoformat(), "2026-12-21T18:05:00-06:00")
        self.assertEqual(legs[2].arrival.isoformat(), "2026-12-21T23:55:00-07:00")
        self.assertEqual((legs[2].departure_zone, legs[2].arrival_zone), ("CST", "MST"))
        block = sum((leg.arrival - leg.departure for leg in legs), timedelta())
        self.assertEqual(block, timedelta(hours=5, minutes=25))

    def test_wrapped_and_flattened(self):
        expected = parse_schedule(SAMPLE, ANCHOR)
        flattened = SAMPLE.lower().replace("\n", " ").replace("sat", "\tSAT\r\n")
        self.assertEqual(parse_schedule(flattened, ANCHOR), expected)

    def test_no_heading_and_flight_prefixes(self):
        legs = parse_schedule(
            "WN 003 JAN 9:25 CDT BWI 12:30 EDT SWA105 BWI 13:30 EDT MDW 14:30 CDT",
            ANCHOR,
        )
        self.assertEqual([leg.number for leg in legs], ["003", "105"])
        self.assertEqual(legs[0].departure.date(), ANCHOR)
        self.assertEqual(legs[1].arrival - legs[1].departure, timedelta(hours=2))

    def test_new_year_and_four_digit_number_after_heading(self):
        text = (
            "Thu Dec 31 2048 MCI 23:30 CST BWI 02:30 EST "
            "Fri Jan 1 999 BWI 03:30 EST MCI 05:30 CST"
        )
        legs = parse_schedule(text, date(2027, 1, 1))
        self.assertEqual(legs[0].departure.date(), date(2026, 12, 31))
        self.assertEqual(legs[0].arrival.date(), date(2027, 1, 1))
        self.assertEqual(legs[1].departure.date(), date(2027, 1, 1))

    def test_overnight_report_and_turn_without_headings(self):
        text = (
            "Report 23:30 PST 8 LAS 00:20 PST DEN 03:30 MST "
            "9 DEN 04:20 MST ORD 07:30 CST"
        )
        legs = parse_schedule(text, ANCHOR)
        self.assertEqual(legs[0].departure.date(), date(2026, 12, 22))
        self.assertEqual(legs[1].departure.date(), date(2026, 12, 22))

    def test_timezone_change_can_make_arrival_clock_earlier(self):
        (leg,) = parse_schedule("1 LAS 01:50 PDT OAK 01:55 PST", ANCHOR)
        self.assertEqual(leg.arrival - leg.departure, timedelta(minutes=65))

    def test_invalid_lines_and_bad_date_do_not_hide_following_day(self):
        text = """Duty 7:50 Block 5:25 Credit 6.20
        12345 SAT 10:00 CST HOU 11:00 CST
        1 SAT 25:00 CST HOU 11:00 CST
        2 SAT 10:00 CST HOU 11:00 XYZ
        Feb 30
        3 SAT 10:00 CST HOU 11:00 CST
        Mar 1, 2027
        4 SAT 10:00 CST HOU 11:00 CST"""
        (leg,) = parse_schedule(text, ANCHOR)
        self.assertEqual(leg.number, "4")
        self.assertEqual(leg.departure.date(), date(2027, 3, 1))

    def test_unrelated_event(self):
        self.assertEqual(parse_schedule("Lunch at 11:30 CST near MCI", ANCHOR), [])
