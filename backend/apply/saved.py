"""Remember the user's answers, and where each one may be used again."""

import re
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, TypeAdapter, ValidationError

from backend.apply.facts import country_of
from backend.apply.greenhouse import ApplyError, Form, Question
from backend.files import write_text
from backend.profile.words import plain_words

ANSWERS_PATH = Path("data/answers.json")

# Whether someone may work somewhere, or wants to, depends on the place.
_ABOUT_PLACE = re.compile(
    r"authori[sz]|right to work|sponsor|visa|work permit|relocat|office|on-?site|"
    r"commute|shift|remote|hybrid|days (a|per) week",
    re.IGNORECASE,
)
_ABOUT_COMPANY = re.compile(
    r"\b(we|our|this (job|role|position|company|opportunity|team)|why|interested|"
    r"hear about|heard about|learn about|refer(red|ral)|relatives?|family)\b",
    re.IGNORECASE,
)
# Case matters here, because "US" is a country.
_US = re.compile(r"\bus\b")
_FOLLOWS_ANOTHER = re.compile(
    r"^if\b|\b(previous|prior) (question|response|answer)", re.IGNORECASE
)


class SavedAnswer(BaseModel):
    question: str
    # "any", "company:mongodb" or "place:India"
    used_for: str
    values: list[str]
    saved_at: datetime


_SavedAnswers = TypeAdapter(dict[str, SavedAnswer])


def load_answers(path: Path) -> dict[str, SavedAnswer]:
    if not path.exists():
        return {}
    try:
        return _SavedAnswers.validate_json(path.read_bytes())
    except ValidationError as exc:
        raise ApplyError(
            f"{path} is damaged. Fix it, or rename it to start with no saved answers."
        ) from exc


def save_answers(saved: dict[str, SavedAnswer], path: Path) -> None:
    text = _SavedAnswers.dump_json(saved, indent=2).decode()
    write_text(path, text + "\n")


def new_answer(question: Question, used_for: str, values: list[str]) -> SavedAnswer:
    return SavedAnswer(
        question=question.label,
        used_for=used_for,
        values=values,
        saved_at=datetime.now(UTC),
    )


def answer_keys(form: Form) -> dict[str, tuple[str, str]]:
    """Return, for each question id, the key its answer is saved under and its use."""
    labels = [question.label for question in form.questions]
    keys = {}
    previous = ""
    for question in form.questions:
        used_for = _used_for(question, form)
        name = plain_words(question.label)
        if follows_another(question) or labels.count(question.label) > 1:
            # "If yes, please explain" means nothing without the question before it.
            name = f"{plain_words(previous)} > {name}"
        keys[question.id] = (f"{used_for} | {name}", used_for)
        previous = question.label
    return keys


def follows_another(question: Question) -> bool:
    return bool(_FOLLOWS_ANOTHER.search(question.label))


def mentions_company(question: Question, form: Form) -> bool:
    label = plain_words(question.label)
    names = {plain_words(form.job.company_name), plain_words(form.job.company)}
    return any(re.search(rf"\b{re.escape(name)}\b", label) for name in names if name)


def _used_for(question: Question, form: Form) -> str:
    label = question.label
    # The place first: a company's jobs in two countries need different answers.
    if _ABOUT_PLACE.search(label):
        return f"place:{country_of(form.job.location)}"
    if (
        mentions_company(question, form)
        or follows_another(question)
        or _ABOUT_COMPANY.search(label)
        or _US.search(label)
    ):
        return f"company:{form.job.company}"
    return "any"
