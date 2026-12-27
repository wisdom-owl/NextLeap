"""Decide which jobs suit the user. Fixed rules only, so the result can be explained."""

import re
from dataclasses import dataclass
from typing import Literal

from backend.apply.facts import country_of
from backend.profile.parser import find_all_in
from backend.profile.schema import Profile
from backend.profile.titles import plain_title
from backend.profile.words import plain_words

# Why a job was left out.
Reason = Literal["role", "level", "experience"]

# From here on, senior jobs suit the user too.
_SENIOR_MONTHS = 60
# How many more years than the user has a job may ask for.
_STRETCH_YEARS = 1

_BEGINNER = {"intern", "internship", "apprentice", "trainee"}
_SENIOR = {
    *("senior", "sr", "staff", "principal", "lead", "manager", "director", "head"),
    *("architect", "vp", "president", "distinguished", "fellow", "chief", "iii", "iv"),
}
# "Software Engineer, Test Automation" is another job than "Software Engineer".
_OTHER_WORK = {"test", "testing", "qa", "gtm", "sales"}
_SAME_CITIES = [
    {"bengaluru", "bangalore", "blr"},
    {"gurugram", "gurgaon"},
    {"mumbai", "bombay"},
    {"delhi", "new delhi", "delhi ncr", "ncr"},
    {"thiruvananthapuram", "trivandrum"},
]
_NUMBERS = dict(
    zip(
        ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"],
        range(1, 11),
        strict=True,
    )
)
_NUMBER = rf"(?:\d{{1,2}}|{'|'.join(_NUMBERS)})"
_YEARS = re.compile(
    rf"\b(?P<low>{_NUMBER})(?:\s*\(\w+\))?\s*"
    rf"(?P<more>\+|plus\b|or more\b|(?:-|–|—|to)\s*{_NUMBER}\b\s*\+?)?\s*"
    r"(?:years?|yrs?)\b",
    re.IGNORECASE,
)
# Around the number, in the same sentence.
_NOT_ASKED = re.compile(
    r"\b(last|past|next|every|within|vest\w*|degree|founded|history|business for|ago)\b"
    r"[^.]{0,12}$",
    re.IGNORECASE,
)
_NOT_ASKED_AFTER = re.compile(
    r"^\W*(ago|old|of age|in business|of history|degree|in a row|running)\b",
    re.IGNORECASE,
)
_OPTIONAL = re.compile(
    r"\b(preferred|preferably|nice to have|bonus|ideally|desirable)\b", re.IGNORECASE
)
# After a comma, "preferably with storage" is about the work and not the years.
_OPTIONAL_AFTER = re.compile(
    r"^[^,(]*\b(preferred|nice to have|a bonus|a plus|desirable)\b", re.IGNORECASE
)
_EXPERIENCE = re.compile(
    r"experience|hands-on|background|track record|expertise", re.IGNORECASE
)
_MINIMUM = re.compile(r"(minimum|at least|min\.?)( of)?\s*$", re.IGNORECASE)
_MOST_YEARS = 20


@dataclass(frozen=True)
class Wishes:
    """What the user is looking for, worked out from the profile."""

    # The words of each role, such as {"data", "engineer"}.
    roles: list[set[str]]
    country: str
    places: list[str]
    months: int | None
    skills: list[str]


def wishes_of(profile: Profile, months: int | None) -> Wishes:
    names = [
        name
        for role in profile.search.roles
        for name in (role.title, *role.similar_titles)
    ]
    return Wishes(
        roles=[set(words) for name in names if (words := plain_title(name).split())],
        country=country_of(profile.resume.location or "") or "India",
        places=profile.details.preferred_locations,
        months=months,
        skills=[item for group in profile.resume.skills for item in group.items],
    )


def is_in_place(location: str, wishes: Wishes) -> bool:
    """Say whether a job is where the user wants to work."""
    if not wishes.places:
        return any(_is_in_country(part, wishes.country) for part in _parts(location))
    return bool(places_of(location, wishes))


def places_of(location: str, wishes: Wishes) -> list[str]:
    """Return the user's preferred locations that a job is in."""
    parts = [(part, f" {plain_words(part)} ") for part in _parts(location)]
    places = []
    for place in wishes.places:
        name = plain_words(place)
        names = next((same for same in _SAME_CITIES if name in same), {name})
        if any(
            any(f" {n} " in words for n in names)
            # A remote job is often open to one country only.
            and (name != "remote" or _is_in_country(part, wishes.country))
            for part, words in parts
        ):
            places.append(place)
    return places


def _parts(location: str) -> list[str]:
    return [part for part in re.split(r"[;|]", location) if part.strip()]


def title_mismatch(title: str, wishes: Wishes) -> Reason | None:
    """Return why a title doesn't suit the user, or None if it does."""
    words = set(plain_title(title).split())
    role = next((role for role in wishes.roles if role <= words), None)
    if role is None:
        return "role"
    # "Member of Technical Staff" is an ordinary engineer.
    plain = plain_words(title).replace("technical staff", "")
    level = set(plain.split()) - role
    if (words | level) & _OTHER_WORK and not role & _OTHER_WORK:
        return "role"
    if level & _BEGINNER:
        return "level"
    is_senior = wishes.months is not None and wishes.months >= _SENIOR_MONTHS
    return "level" if level & _SENIOR and not is_senior else None


def years_asked(description: str) -> tuple[int, str] | None:
    """Return the years of experience a job asks for, and how it says so."""
    asked = []
    for sentence in re.split(r"(?<=[.!?;])\s+|\n", description):
        for match in _YEARS.finditer(sentence):
            before, after = sentence[: match.start()], sentence[match.end() :]
            low = _NUMBERS.get(match["low"].lower()) or int(match["low"])
            is_requirement = (
                match["more"]
                or _MINIMUM.search(before)
                or _EXPERIENCE.search(after[:80])
            )
            if (
                is_requirement
                and low <= _MOST_YEARS
                and not _NOT_ASKED.search(before)
                and not _NOT_ASKED_AFTER.search(after)
                and not _OPTIONAL.search(before)
                and not _OPTIONAL_AFTER.search(after)
            ):
                asked.append((low, " ".join(match[0].split())))
    return max(asked, key=lambda years: years[0], default=None)


def asks_too_much(years: int, wishes: Wishes) -> bool:
    return wishes.months is not None and years > wishes.months / 12 + _STRETCH_YEARS


def matching_skills(description: str, wishes: Wishes) -> list[str]:
    # Single letters, such as C or R, appear in too many other words.
    return find_all_in([s for s in wishes.skills if len(s) > 1], description)


def _is_in_country(place: str, country: str) -> bool:
    return country_of(place) == country or (
        f" {plain_words(country)} " in f" {plain_words(place)} "
    )
