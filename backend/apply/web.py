"""Ask the application systems for their public pages and lists."""

import threading
import time
from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx

from backend.apply.forms import TemporaryError

# Shared, as a new connection for each request makes a search many times slower.
# It keeps no cookies, so the systems can't connect one request with another.
_client = httpx.Client(
    timeout=20, cookies=CookieJar(DefaultCookiePolicy(allowed_domains=[]))
)
# A busy system refuses a second try that comes at once.
_RETRY_SECONDS = 1.0
# Seconds between requests. Greenhouse refuses everything for a while after about 500
# in a minute, and a search with many companies would miss jobs.
# freehire.me allows 300 in a minute.
_SPACING = {"boards-api.greenhouse.io": 0.13, "freehire.me": 0.25}
_next_turn: dict[str, float] = {}
_turns = threading.Lock()


def get(url: str, **query: str) -> httpx.Response:
    return _send("GET", url, params=query)


def ask(url: str, question: dict) -> httpx.Response:
    """Send a query that only reads, on systems that expect it as a POST."""
    return _send("POST", url, json=question)


def _send(method: str, url: str, **content: dict) -> httpx.Response:
    host = httpx.URL(url).host
    # All of these only read, so a second try can't do anything twice.
    for is_last in (False, True):
        if is_last:
            time.sleep(_RETRY_SECONDS)
        _wait_for_turn(host)
        try:
            response = _client.request(method, url, **content)
        except httpx.HTTPError as exc:
            if is_last:
                raise TemporaryError(
                    f"Could not reach {host}. Check your internet connection and try "
                    "again."
                ) from exc
            continue
        # Otherwise a site that is down would look like a closed job.
        if response.status_code == 429 or response.status_code >= 500:
            if is_last:
                raise TemporaryError(f"{host} has a problem now. Try again later.")
            continue
        return response
    raise AssertionError


def _wait_for_turn(host: str) -> None:
    if host not in _SPACING:
        return
    with _turns:
        turn = max(time.monotonic(), _next_turn.get(host, 0))
        _next_turn[host] = turn + _SPACING[host]
    time.sleep(max(0, turn - time.monotonic()))
