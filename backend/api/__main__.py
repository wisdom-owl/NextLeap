"""Start the app: python -m backend.api

With --quiet it runs without a terminal and writes problems to data/nextleap.log.
"""

import logging
import socket
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

import uvicorn

from backend.api.app import app

# This address keeps the app, and the personal data in it, on this computer.
_HOST, _PORT = "127.0.0.1", 8000
_LOG_PATH = Path("data/nextleap.log")


class _PrivateFormatter(logging.Formatter):
    """Leaves out the text of errors, which can contain the user's answers."""

    def formatException(self, ei) -> str:  # noqa: N802
        kind, _, trace = ei
        lines = traceback.format_tb(trace)
        return "".join([*lines, kind.__name__ if kind else ""])


def _write_log() -> None:
    _LOG_PATH.parent.mkdir(exist_ok=True)
    handler = RotatingFileHandler(
        _LOG_PATH, maxBytes=200_000, backupCount=1, encoding="utf-8"
    )
    handler.setFormatter(_PrivateFormatter("%(asctime)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.WARNING, handlers=[handler])


def _is_running() -> bool:
    with socket.socket() as connection:
        connection.settimeout(1)
        return connection.connect_ex((_HOST, _PORT)) == 0


def main() -> int:
    is_quiet = "--quiet" in sys.argv
    if is_quiet:
        _write_log()
    if _is_running():
        message = f"NextLeap is already running. Open http://{_HOST}:{_PORT}"
        if is_quiet:
            logging.warning(message)
        else:
            print(message)
        return 1
    # Uvicorn's own log goes to the terminal, which a quiet start doesn't have.
    log = {"log_config": None, "access_log": False} if is_quiet else {}
    server = uvicorn.Server(uvicorn.Config(app, host=_HOST, port=_PORT, **log))

    def stop() -> None:
        server.should_exit = True

    app.state.stop = stop
    server.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
