"""Hide contact details before resume text leaves this computer."""

import re
from dataclasses import dataclass

PLACEHOLDER = re.compile(r"\b(?:NAME|EMAIL|PHONE|LINK)_\d+\b")

_EMAIL = re.compile(r"(?:mailto:)?([\w.+-]+@[\w-]+(?:\.[\w-]+)+)")
_LINK = re.compile(
    r"(?:https?://|www\.|(?:linkedin|github)\.com/)"
    r"(?:[^\s()<>\[\]|]|\([^\s()<>]*\))+(?<![.,;:*])",
    re.IGNORECASE,
)
_PHONE = re.compile(r"(?:tel:)?(\+?\(?\d[\d \t().-]{8,}\d)")
_FIRST_HEADING = re.compile(r"^(#+)[ \t]+(.+)$", re.MULTILINE)
_NOT_A_NAME = re.compile(
    r"resume|résumé|cv|curriculum|vitae|experience|employment|history|education|skills"
    r"|projects|summary|objective|profile|about|contact|achievements|awards"
    r"|certifications|languages|interests|publications",
    re.IGNORECASE,
)
# Two to four words, each starting with a capital or being an initial.
_BOLD_NAME = re.compile(
    r"\*\*((?:[^\W\d_a-z][\w'’.-]*)(?: [^\W\d_a-z][\w'’.-]*){1,3})\*\*"
)


@dataclass(frozen=True)
class HiddenContact:
    """Resume text with placeholders, and the real value behind each one."""

    text: str
    values: dict[str, str]

    def restore(self, text: str) -> str:
        return PLACEHOLDER.sub(lambda m: self.values.get(m[0], m[0]), text)

    def all(self, kind: str) -> dict[str, str]:
        """Return the hidden values of one kind, such as "LINK", in resume order."""
        return {k: v for k, v in self.values.items() if k.startswith(f"{kind}_")}

    def first(self, kind: str) -> str | None:
        return next(iter(self.all(kind).values()), None)


def hide_contact(markdown: str) -> HiddenContact:
    """Replace the name, emails, phone numbers and links with placeholders."""
    placeholders: dict[tuple[str, str], str] = {}

    def hide(kind: str, value: str) -> str:
        number = sum(k == kind for k, _ in placeholders) + 1
        return placeholders.setdefault((kind, value), f"{kind}_{number}")

    def hide_phone(match: re.Match[str]) -> str:
        # Year ranges look similar but have fewer digits.
        digits = sum(char.isdigit() for char in match[1])
        return hide("PHONE", match[1]) if 10 <= digits <= 15 else match[0]

    text = _EMAIL.sub(lambda m: hide("EMAIL", m[1]), markdown)
    text = _LINK.sub(lambda m: hide("LINK", m[0]), text)
    text = _PHONE.sub(hide_phone, text)
    name = _find_name(text)
    if name:
        text = re.sub(
            re.escape(name), lambda m: hide("NAME", name), text, flags=re.IGNORECASE
        )
    return HiddenContact(text, {p: value for (_, value), p in placeholders.items()})


def _find_name(markdown: str) -> str | None:
    """Return the resume's title if it looks like a person's name."""
    heading = _FIRST_HEADING.search(markdown)
    if not heading or heading[1] != "#":
        return None
    title = re.sub(r"</?u>|[*_]", "", heading[2]).strip()
    # Some PDFs run the name into the contact line above the first section.
    above = _BOLD_NAME.findall(markdown[: heading.start()])
    return next((name for name in (title, *above) if _could_be_name(name)), None)


def _could_be_name(text: str) -> bool:
    is_section = any(_NOT_A_NAME.fullmatch(word.strip(":")) for word in text.split())
    return bool(text) and not is_section and not re.search(r"\d", text)
