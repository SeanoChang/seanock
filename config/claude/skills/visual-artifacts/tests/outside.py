"""Outside files for the page tests: each one is fetched once, then served from memory.

The pages under test load fonts and libraries from a few public hosts, as
published pages do. A run of the suite opened several hundred pages, so one
slow answer failed the run after 30 seconds (seen twice in CI on 2026-12-25).
The content is still the real one. Only how often it is fetched changes.
"""
from urllib.parse import urlsplit

TRIES, SECONDS = 3, 8     # together below the 30 seconds that render_check waits for a page
PACKING = ("content-encoding", "content-length", "transfer-encoding")


class Outside:
    def __init__(self):
        self.files = {}
        self.fetched = 0

    def answer(self, route):
        url = route.request.url
        got = self.files.get(url) or self._fetch(route)
        if got is None:     # no answer in any try: the page sees a failed request, and the check names it
            route.abort()
            return
        self.files[url] = got
        route.fulfill(**got)

    def _fetch(self, route):
        for _ in range(TRIES):
            self.fetched += 1
            try:
                got = route.fetch(timeout=SECONDS * 1000)
                if got.status < 500 and got.status != 429:
                    # The body is unpacked already, so the headers about its packing go.
                    headers = {k: v for k, v in got.headers.items() if k.lower() not in PACKING}
                    return {"status": got.status, "headers": headers, "body": got.body()}
            except Exception:  # noqa: BLE001  a slow host, or one that is not there
                continue
        return None

    def wrap(self, real):
        """`real` makes a browser context; the one that comes back asks this object for outside files."""
        def new_context(browser, **options):
            context = real(browser, **options)
            context.route(is_outside, self.answer)
            return context
        return new_context


def is_outside(url):
    parts = urlsplit(url)
    return parts.scheme in ("http", "https") and parts.hostname not in ("127.0.0.1", "localhost")
