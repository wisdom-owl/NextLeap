"""Compare texts by their words."""

import re


def plain_words(text: str) -> str:
    """Return the words of a text, so that small spelling differences don't matter."""
    return " ".join(re.findall(r"[^\W_]+", text.casefold().replace("’", "'")))
