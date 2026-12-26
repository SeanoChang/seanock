"""The store of outside files: one fetch for each file, a few tries, and never a hang."""
import pytest

from outside import TRIES, Outside, is_outside


class Got:
    def __init__(self, status=200, body=b"x"):
        self.status, self.headers = status, {"content-type": "text/css", "Content-Encoding": "gzip"}
        self._body = body

    def body(self):
        return self._body


class Route:
    """A stand-in for one request of a page. `answers` are what the host gives, try by try."""

    def __init__(self, url, *answers):
        self.request = type("Request", (), {"url": url})
        self.answers, self.timeouts, self.end = list(answers), [], None

    def fetch(self, timeout):
        self.timeouts.append(timeout)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def fulfill(self, **got):
        self.end = got

    def abort(self):
        self.end = "aborted"


def test_a_file_is_fetched_once():
    store = Outside()
    first, second, other = Route("https://a/x", Got()), Route("https://a/x"), Route("https://a/y", Got(404, b"no"))
    for route in (first, second, other):
        store.answer(route)
    assert first.end == second.end == {"status": 200, "headers": {"content-type": "text/css"}, "body": b"x"}
    assert other.end["status"] == 404, "a file that is not there is an answer, and it stays one"
    assert store.fetched == 2


@pytest.mark.parametrize("first", [TimeoutError(), Got(503), Got(429)], ids=["timeout", "503", "429"])
def test_a_slow_or_broken_host_is_tried_again(first):
    store, route = Outside(), Route("https://a/x", first, Got())
    store.answer(route)
    assert route.end["status"] == 200 and store.fetched == 2


def test_a_third_try_is_the_last_one():
    store, route = Outside(), Route("https://a/x", Got(503), TimeoutError(), Got())
    store.answer(route)
    assert route.end["status"] == 200 and store.fetched == 3 == TRIES


def test_a_host_that_never_answers_fails_the_request_before_the_page_gives_up():
    """render_check waits 30 seconds for a page. A failure is not kept: the
    next page asks again, since the host may be back."""
    store = Outside()
    route, later = Route("https://a/x", *[TimeoutError()] * TRIES), Route("https://a/x", Got())
    store.answer(route)
    assert route.end == "aborted" and sum(route.timeouts) <= 25_000
    store.answer(later)
    assert later.end["status"] == 200


@pytest.mark.parametrize("url, outside", [("https://fonts.googleapis.com/css2", True), ("http://127.0.0.1:4000/a.html", False),
                                          ("http://localhost:1/x", False), ("data:text/css,x", False), ("blob:http://127.0.0.1/1", False)])
def test_only_other_hosts_are_outside(url, outside):
    assert is_outside(url) is outside


@pytest.mark.slow
def test_a_page_check_takes_its_outside_files_from_the_store(outside, tmp_path):
    import test_render_check as t

    before = outside.fetched
    t.rendered(tmp_path, t.GOOD)
    assert "https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js" in outside.files
    one = outside.fetched
    t.rendered(tmp_path, t.GOOD)
    assert outside.fetched == one, "the second page fetched a file again"
    assert one >= before
