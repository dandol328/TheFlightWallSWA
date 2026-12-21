"""Read a public iCloud ICS URL without sending it to the wall."""

import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout

from .schedule import Leg, parse_schedule

MAX_BYTES = 5 * 1024 * 1024
SAMPLE = """Mon Dec 21
Report 17:35 CST
802 MCI 18:05 CST   SAT 20:05 CST
3779 SAT 20:45 CST   HOU 21:45 CST
2048 HOU 22:30 CST   ABQ 23:55 MST
Duty 7:50 Block 5:25 Credit 6.20"""


def demo(now: datetime) -> list[Leg]:
    """Repeat the example each day, keeping the printed time offsets."""
    day = now.astimezone(timezone(timedelta(hours=-6))).date()
    # Keep the previous duty visible until 30 minutes after landing in ABQ.
    for offset in (-1, 0, 1):
        anchor = day + timedelta(days=offset)
        legs = parse_schedule(SAMPLE.split("\n", 1)[1], anchor)
        if legs[-1].arrival + timedelta(minutes=30) > now:
            return legs
    raise ValueError("Invalid demo")


def feed_url(value: str) -> str:
    parts = urlsplit(value.strip())
    if (
        parts.scheme not in ("webcal", "https")
        or not re.fullmatch(r"(?:[a-z0-9-]+\.)*icloud\.com", parts.netloc.lower())
        or not parts.path.startswith("/published/")
        or not parts.path.removeprefix("/published/").strip("/")
        or parts.fragment
    ):
        raise ValueError("Expected a public iCloud calendar")
    return parts._replace(scheme="https").geturl()


async def download(session: ClientSession, url: str) -> bytes:
    try:
        for _ in range(4):
            url = feed_url(url)
            async with session.get(
                url, allow_redirects=False, timeout=ClientTimeout(total=25)
            ) as response:
                if response.status in (301, 302, 303, 307, 308):
                    url = urljoin(url, response.headers["Location"])
                    continue
                if response.status != 200:
                    break
                raw = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    raw.extend(chunk)
                    if len(raw) > MAX_BYTES:
                        raise ValueError("Calendar too large")
                return bytes(raw)
    except (ClientError, TimeoutError, ValueError, KeyError):
        pass
    raise ValueError("Could not read iCloud calendar")
