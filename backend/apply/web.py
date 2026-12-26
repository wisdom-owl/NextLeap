"""Ask the application systems for their public pages and lists."""

import httpx

from backend.apply.forms import TemporaryError


def get(url: str, **query: str) -> httpx.Response:
    return _send("GET", url, params=query)


def ask(url: str, question: dict) -> httpx.Response:
    """Send a query that only reads, on systems that expect it as a POST."""
    return _send("POST", url, json=question)


def _send(method: str, url: str, **content: dict) -> httpx.Response:
    host = httpx.URL(url).host
    # All of these only read, so a second try can't do anything twice.
    for is_last in (False, True):
        try:
            response = httpx.request(method, url, timeout=20, **content)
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
