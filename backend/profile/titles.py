"""Compare job titles, which every company words differently."""

import re

from backend.profile.words import plain_words

_LEVEL = re.compile(
    r"\b(senior|sr|junior|jr|lead|staff|principal|associate|entry level|"
    r"i|ii|iii|iv|v|[a-z]?\d)\b"
)
_SAME_WORDS = [
    (r"\bquality assurance\b", "qa"),
    (r"\bsoftware quality engineer\b", "software qa engineer"),
    (r"\bsde\b|\bsoftware development engineer\b", "software engineer"),
    (r"\bdeveloper\b", "engineer"),
    (r"\bback end\b", "backend"),
    (r"\bfront end\b", "frontend"),
    (r"\bfull stack\b", "fullstack"),
    (r"\bmachine learning\b", "ml"),
    (r"\bartificial intelligence\b", "ai"),
    (r"\bgenerative ai\b|\bgen ai\b", "genai"),
]


def plain_title(title: str) -> str:
    """Return a title in common words, without its level."""
    words = plain_words(title)
    for wording, same in _SAME_WORDS:
        words = re.sub(wording, same, words)
    return " ".join(_LEVEL.sub(" ", words).split())


def main_title(title: str) -> str:
    """Return a title in common words, without its level, team or place."""
    # "Software Engineer, Payments", "Software Engineer (Pune)"
    main = re.split(r"[,(|:/]|\s[-–—]\s", title)[0]
    return plain_title(main) or plain_title(title) or plain_words(title)
