"""Ask the application systems for their public pages and lists."""

import httpx

from backend.apply.forms import ApplyError


def get(url: str, **query: str) -> httpx.Response:
    return _send("GET", url, params=query)


def ask(url: str, question: dict) -> httpx.Response:
    """Send a query that only reads, on systems that expect it as a POST."""
    return _send("POST", url, json=question)


def _send(method: str, url: str, **content: dict) -> httpx.Response:
    # All of these only read, so a second try can't do anything twice.
    for is_last in (False, True):
        try:
            return httpx.request(method, url, timeout=20, **content)
        except httpx.HTTPError as exc:
            if is_last:
                raise ApplyError(
                    f"Could not reach {httpx.URL(url).host}. Check your internet "
                    "connection and try again."
                ) from exc
    raise AssertionError
