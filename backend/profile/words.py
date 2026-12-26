"""Compare texts by their words."""

import re

# "Acme" and "Acme India Pvt. Ltd." are the same company.
_NOT_THE_NAME = {"private", "pvt", "limited", "ltd", "llp", "llc", "inc", "india"}


def plain_words(text: str) -> str:
    """Return the words of a text, so that small spelling differences don't matter."""
    return " ".join(re.findall(r"[^\W_]+", text.casefold().replace("’", "'")))


def company_key(name: str) -> str:
    """Return the same text for every way to write a company's name."""
    words = plain_words(re.sub(r"\(.*?\)", " ", name) or name).split()
    return "-".join([word for word in words if word not in _NOT_THE_NAME] or words)
