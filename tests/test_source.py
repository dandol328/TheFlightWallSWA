"""iCloud URL and transport handling without private data."""

from unittest import IsolatedAsyncioTestCase
from unittest.mock import MagicMock, patch

from custom_components.flightwall_swa.source import download, feed_url

URL = "webcal://p42-caldav.icloud.com/published/2/example"
HTTPS = URL.replace("webcal", "https")


async def chunks():
    yield b"first"
    yield b"second"


class SourceTests(IsolatedAsyncioTestCase):
    def test_url_scope(self):
        self.assertEqual(feed_url(URL), HTTPS)
        for value in (
            "http://icloud.com/published/example",
            "https://icloud.com.example.com/published/a",
            "https://icloud.com/",
            "https://test@icloud.com/published/b",
        ):
            with self.assertRaises(ValueError):
                feed_url(value)

    async def test_download_and_size(self):
        session = MagicMock()
        response = session.get.return_value.__aenter__.return_value
        response.status = 200
        response.content.iter_chunked = MagicMock(side_effect=lambda _: chunks())
        self.assertEqual(await download(session, URL), b"firstsecond")
        self.assertEqual(session.get.call_args.args[0], HTTPS)
        with (
            patch("custom_components.flightwall_swa.source.MAX_BYTES", 6),
            self.assertRaises(ValueError),
        ):
            await download(session, URL)

    async def test_redirect_guard(self):
        session = MagicMock()
        response = session.get.return_value.__aenter__.return_value
        response.status = 302
        response.headers = {"Location": "https://example.org/calendar"}
        with self.assertRaises(ValueError):
            await download(session, URL)
        session.get.assert_called_once()
