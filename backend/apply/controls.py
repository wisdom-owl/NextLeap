"""Fill single controls on a page, checking that each value was accepted."""

import re
from collections.abc import Callable

from playwright.sync_api import Locator, Page

from backend.profile.words import plain_words

WAIT_MS = 6_000


class NotFilledError(Exception):
    """One field could not be filled. The message is safe to show."""


def type_text(field: Locator, value: str) -> None:
    if field.get_attribute("type") == "number" and not is_number(value):
        raise NotFilledError(f"The form only takes a number here, not: {value}")
    field.fill(value, timeout=WAIT_MS)
    shown = field.input_value()
    if shown.split() != value.split():
        raise NotFilledError(f"The form changed it to: {shown or 'nothing'}")


def tick(page: Page, boxes: Locator, value: str) -> None:
    """Tick the checkbox or radio button whose label is the value."""
    for box in boxes.all():
        label = page.locator(f'label[for="{box.get_attribute("id")}"]')
        if plain_words(label.inner_text()) == plain_words(value):
            box.check(timeout=WAIT_MS)
            return
    raise NotFilledError(f"This option isn't on the form: {value}")


def choose_typed(
    field: Locator,
    options: Locator,
    value: str,
    is_place: bool = False,
    strip: re.Pattern[str] | None = None,
) -> None:
    """Type into a searchable list and click the option that matches.

    `strip` is a part the options have that the value doesn't.
    """
    field.click(timeout=WAIT_MS)
    # Places are found by city; the rest of the text picks the right one.
    field.press_sequentially(value.split(",")[0] if is_place else value, delay=20)
    same = is_same_place if is_place else is_same
    try:
        pick(options, value, lambda o, v: same(strip.sub("", o) if strip else o, v))
    except NotFilledError:
        country = value.split(",")[-1].strip()
        if not is_place or country == value:
            raise
        # Some lists only have countries.
        field.fill("")
        field.press_sequentially(country, delay=20)
        try:
            pick(options, country, is_same)
        except NotFilledError:
            raise NotFilledError(f"This option isn't in the list: {value}") from None


def pick(options: Locator, value: str, same: Callable[[str, str], bool]) -> None:
    """Click the matching option, waiting for it as some lists load while typing."""
    for _ in range(WAIT_MS // 200):
        for index, text in enumerate(options.all_inner_texts()):
            if same(text, value):
                options.nth(index).click(timeout=WAIT_MS)
                return
        options.page.wait_for_timeout(200)
    raise NotFilledError(f"This option isn't in the list: {value}")


def is_same_place(option: str, value: str) -> bool:
    """Match "Pune, Maharashtra, India" to the "Pune, India" of a resume."""
    parts = [plain_words(part) for part in value.split(",")]
    shown = [plain_words(part) for part in option.split(",")]
    # Lever shortens the country.
    shown = ["india" if part == "ind" else part for part in shown]
    return parts[0] == shown[0] and set(parts) <= set(shown)


def is_number(text: str) -> bool:
    return re.fullmatch(r"-?\d+(\.\d+)?", text.strip()) is not None


def is_same(option: str, value: str) -> bool:
    return plain_words(option) == plain_words(value)
