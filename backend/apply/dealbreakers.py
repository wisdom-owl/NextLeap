"""Find questions on a form that the user's own facts are likely to fail."""

import re
from collections.abc import Mapping
from dataclasses import replace
from datetime import date

from backend.apply.answers import Answer
from backend.apply.facts import collect_facts
from backend.apply.forms import Form, Question
from backend.jobs.match import (
    Wishes,
    asks_too_much,
    is_in_place,
    wishes_of,
    years_asked,
)
from backend.profile.experience import months_worked
from backend.profile.schema import Profile
from backend.profile.words import plain_words

_AT_A_PLACE = re.compile(
    r"\b(relocat\w*|on-?site|in-?office|office|commut\w*|hybrid|wfo)\b", re.IGNORECASE
)
_MAY_WORK = re.compile(
    r"\b(authori[sz]ed|right|eligible|permitted|legally able) to work\b", re.IGNORECASE
)
# "Will you need a visa?" is good to answer with No.
_NEEDS_HELP = re.compile(r"\b(sponsor\w*|requir\w*|need)\b", re.IGNORECASE)
# These say nothing about the city.
_NO_CITY = {"india", "ind", "in", "remote", "hybrid", "onsite", "office", "multiple"}
_MOST_LETTERS = 160


def find_dealbreakers(
    form: Form, profile: Profile, answers: Mapping[str, Answer]
) -> list[str]:
    """Return what may rule the user out, each with the reason.

    Says nothing where the question or the user's side isn't clear.
    """
    months = months_worked(profile.resume.experience, date.today())
    wishes = wishes_of(profile, months)
    found: dict[str, str] = {}
    for question in form.questions:
        if question.kind in ("consent", "file"):
            continue
        for check, reason in (
            ("years", _too_few_years(question, profile, wishes)),
            ("place", _wrong_place(question, form, profile, wishes)),
            ("permission", _may_not_work(question, answers.get(question.id))),
        ):
            if reason:
                label = " ".join(question.label.split())
                if len(label) > _MOST_LETTERS:
                    label = f"{label[:_MOST_LETTERS]}…"
                # One of each is enough, as forms repeat such questions.
                found.setdefault(check, f'Asks "{label}" {reason}')
    return list(found.values())


def _too_few_years(question: Question, profile: Profile, wishes: Wishes) -> str:
    # Nobody has more years with one skill than in total.
    asked = years_asked(question.label)
    if not asked or not asks_too_much(asked[0], wishes):
        return ""
    total = collect_facts(profile).get("total_experience")
    return f"Your resume shows {total.text} in total." if total else ""


def _wrong_place(
    question: Question, form: Form, profile: Profile, wishes: Wishes
) -> str:
    home = (profile.resume.location or "").split(",")[0].strip()
    if (
        profile.details.relocate is not False
        or not home
        or not _AT_A_PLACE.search(question.label)
    ):
        return ""
    location = form.job.location
    words = set(plain_words(location).split())
    if "remote" in words or not words - _NO_CITY:
        return ""
    near = replace(wishes, places=[home, *profile.details.preferred_locations])
    if is_in_place(location, near) or is_in_place(question.label, near):
        return ""
    return f"The job is in {location}, and your profile says you won't relocate."


def _may_not_work(question: Question, answer: Answer | None) -> str:
    if (
        not answer
        or not _MAY_WORK.search(question.label)
        or _NEEDS_HELP.search(question.label)
        or not any(re.match(r"no\b", value, re.IGNORECASE) for value in answer.values)
    ):
        return ""
    return "You answered No to this before."
