"""What the profile says about the user, in the form application forms ask for."""

import re
from dataclasses import dataclass
from datetime import date
from typing import Literal

from backend.apply.forms import Question
from backend.profile.experience import months_worked, parse_month
from backend.profile.schema import Profile
from backend.profile.words import plain_words

_INDIA = re.compile(
    r"\b(india|ind|bengaluru|bangalore|gurugram|gurgaon|hyderabad|pune|mumbai|navi "
    r"mumbai|chennai|new delhi|delhi|noida|kolkata|ahmedabad|jaipur|kochi|chandigarh|"
    r"indore|coimbatore|thiruvananthapuram|trivandrum)\b"
)
# How many of the unit a number counts in fit in each unit an option may use.
_UNITS = {
    "days": {"day": 1, "week": 7, "month": 30},
    "years": {"year": 1, "yr": 1, "month": 1 / 12},
}


@dataclass(frozen=True)
class Fact:
    text: str
    # Set when the fact can be matched to a range, such as "2-3 years".
    number: float | None = None
    unit: Literal["days", "years"] = "years"


def collect_facts(profile: Profile) -> dict[str, Fact]:
    """Return every known fact by name. Unknown facts are left out."""
    personal, details, resume = profile.personal, profile.details, profile.resume
    links = personal.links
    job = resume.experience[0] if resume.experience else None
    school = resume.education[0] if resume.education else None
    first, _, last = (personal.name or "").strip().partition(" ")
    home = resume.location or ""
    texts = {
        "full_name": personal.name,
        "first_name": first,
        "last_name": last.strip(),
        "email": personal.email,
        "phone": personal.phone,
        "linkedin": _link(links, "linkedin.com"),
        "github": _link(links, "github.com"),
        "website": next(
            (x for x in links if not re.search(r"(linkedin|github)\.com", x, re.I)), ""
        ),
        "current_location": home,
        "country": country_of(home) if home else "",
        "latest_employer": job and job.company,
        "latest_job_title": job and job.title,
        "current_ctc": _lakhs(details.current_ctc_lpa),
        "expected_ctc": _lakhs(details.expected_ctc_lpa),
        "gender": details.gender,
        "willing_to_relocate": {True: "Yes", False: "No", None: ""}[details.relocate],
        "preferred_locations": ", ".join(details.preferred_locations),
        "college": school and school.institution,
        "degree": school and school.degree,
        "grade": school and school.grade,
    }
    facts = {name: Fact(text.strip()) for name, text in texts.items() if text}
    if details.notice_period_days is not None:
        days = details.notice_period_days
        facts["notice_period"] = Fact(f"{days} days", days, "days")
    if months := months_worked(resume.experience, date.today()):
        facts["total_experience"] = Fact(_duration(months), months / 12)
    return facts


def is_working(profile: Profile) -> bool:
    """Say whether the latest job on the resume is still going on."""
    jobs = profile.resume.experience
    now = parse_month("present", 1)
    return bool(jobs) and parse_month(jobs[0].end, 1) == now


def country_of(place: str) -> str:
    """Return the country of a place, or the place itself if it isn't clear."""
    parts = [part for part in re.split(r"[;|/]", place) if part.strip()]
    if parts and all(_INDIA.search(part.casefold()) for part in parts):
        return "India"
    return place.strip()


def fit(question: Question, fact: Fact) -> list[str]:
    """Return the fact as an answer to the question, or nothing if none fits."""
    if question.kind == "number":
        return _as_number(question, fact)
    if question.kind == "date":
        return []
    if question.kind not in ("choice", "choices"):
        return [fact.text]
    value = plain_words(fact.text)
    exact = [o for o in question.options if plain_words(o) == value]
    if exact:
        return exact[:1]
    if value in ("yes", "no"):
        matches = [o for o in question.options if plain_words(o).split()[:1] == [value]]
    elif value == "prefer not to say":
        decline = r"\b(decline|prefer not|don.?t wish|do not wish)\b"
        matches = [o for o in question.options if re.search(decline, o, re.I)]
    elif fact.number is not None:
        matches = [o for o in question.options if _covers(o, fact)]
    else:
        matches = []
    # Two fitting options, such as "0-2" and "2-3" for 2, are the user's to settle.
    return matches if len(matches) == 1 else []


def _as_number(question: Question, fact: Fact) -> list[str]:
    """Return the fact as a bare number. Pay is left out, as its unit isn't clear."""
    if fact.number is None:
        return []
    number = fact.number
    if "month" in question.label.casefold():
        number = number / 30 if fact.unit == "days" else number * 12
    return [f"{round(number, 1):g}"]


def _covers(option: str, fact: Fact) -> bool:
    text = option.casefold()
    numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)]
    scale = next((f for u, f in _UNITS[fact.unit].items() if u in text), 1)
    if not numbers or fact.number is None:
        return False
    low, high = numbers[0] * scale, numbers[-1] * scale
    if re.search(r"less than|under|up to|<|below", text):
        return fact.number <= high
    if re.search(r"\+|more than|over|or more|above|>", text):
        return fact.number >= low
    return low <= fact.number <= high


def _link(links: list[str], site: str) -> str:
    return next((link for link in links if site in link.casefold()), "")


def _lakhs(amount: float | None) -> str:
    return "" if amount is None else f"{amount:g} LPA"


def _duration(months: int) -> str:
    years, rest = divmod(months, 12)
    parts = [(years, "year"), (rest, "month")]
    return " ".join(f"{n} {unit}{'s' * (n != 1)}" for n, unit in parts if n)
