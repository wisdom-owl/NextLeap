"""Decide the answer to every question on a form, and which ones the user must give."""

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel

from backend.apply.controls import is_number
from backend.apply.facts import Fact, collect_facts, fit, is_working
from backend.apply.forms import ApplyError, Form, Question, is_resume
from backend.apply.greenhouse import find_school
from backend.apply.saved import (
    SavedAnswer,
    answer_keys,
    follows_another,
    mentions_company,
    new_answer,
)
from backend.apply.suggest import suggest_answers
from backend.llm.client import LLMError, LLMLimitError
from backend.profile.experience import parse_month
from backend.profile.schema import Profile
from backend.profile.words import plain_words

# ready: known. check: likely, but look at it. ask: only the user knows.
# optional: may stay empty. form: the user reads and accepts it on the form itself.
Status = Literal["ready", "check", "ask", "optional", "form"]


class Answer(BaseModel):
    values: list[str] = []
    status: Status
    note: str = ""


_CONSENT = re.compile(
    r"\b(i|you|and) (hereby )?(agree|acknowledge|understand|consent|certify|confirm|"
    r"affirm|accept)\b|\byour (agreement|consent|acknowledgement)\b|confirm receipt|"
    r"by (clicking|checking|selecting|submitting)",
    re.IGNORECASE,
)
# Questions the AI must never answer. It may still point to the user's own answer.
_ONLY_THE_USER = re.compile(
    r"\b(ctc|salary|compensation|pay|wages?|remuneration|stipend|bonus|"
    r"authori[sz]\w*|right to work|sponsor\w*|visa|permit|citizen\w*|nationality|"
    r"passport|export|sanction\w*|legal\w*|agree\w*|consent|restrict\w*|"
    r"non-?compete|convict\w*|criminal|government|conflicts?|relatives?|family|"
    r"relationship|referred|gender|sex|race|ethnic\w*|veteran|disabilit\w*|"
    r"accommodat\w*|adjustments?|religio\w*|caste|pronouns?|orientation|marital|"
    r"age|years old|date of birth|opt-?in|address)\b",
    re.IGNORECASE,
)
_PAY = {"current_ctc", "expected_ctc"}
_OTHER_PAY = re.compile(
    r"\b(fixed|variable|base|split|breakup|bonus|month\w*|hour\w*|usd|eur|gbp)\b|[$€£]",
    re.IGNORECASE,
)
_CHANGES_OVER_TIME = re.compile(
    r"\b(ctc|salary|pay|compensation|notice|experience|current\w*|start|join)\b",
    re.IGNORECASE,
)
_WORKED_HERE = re.compile(
    r"\b(work|worked|employed|employee|employment|contracted|consulted)\b",
    re.IGNORECASE,
)

_BY_ID = {
    "full_name": "full_name",
    "first_name": "first_name",
    "last_name": "last_name",
    "preferred_name": "first_name",
    "email": "email",
    "country": "country",
    "phone": "phone",
    "candidate-location": "current_location",
    "company-name-0": "latest_employer",
    "title-0": "latest_job_title",
}
# Changed on the Profile page, so a form never keeps an old phone number.
_NOT_SAVED = {"full_name", "first_name", "last_name", "email", "phone"}

_YOUR = (
    r"(please (share|provide|indicate) |what is |what are |what s |who is |where is )?"
    r"(the name of )?(your )?"
)
_PAY_WORDS = r"(annual )?(ctc|salary|compensation|pay)"
_PAY_END = r"( in (lpa|lakhs)| yearly)?( for this (role|position))?"
_NOW = r"current( or (previous|most recent|last))? "
# Wordings common enough to recognise without the AI. The last item says if the
# user should still check the answer.
_BY_WORDING = [
    (
        r"(phone|mobile|cell)( phone)?( number)?|(contact|telephone) number",
        "phone",
        False,
    ),
    (_YOUR + r"preferred name( if applicable)?", "first_name", False),
    (r"linkedin( profile)?( url| link)?", "linkedin", False),
    (r"github( profile| other)?( url| link)?", "github", False),
    (r"(personal )?(website|portfolio)( url| link)?", "website", False),
    (
        _YOUR + _NOW + r"(company|employer)( employer)?( name)?",
        "latest_employer",
        False,
    ),
    (_YOUR + _NOW + r"(job )?(title|role|designation)", "latest_job_title", False),
    (
        _YOUR + r"current location|where are you (currently )?located",
        "current_location",
        False,
    ),
    (_YOUR + r"current country of residence", "country", False),
    (r".*\bcountry where you currently reside", "country", False),
    (_YOUR + r"(current |official )?notice period( in days)?", "notice_period", False),
    (
        r"how long is your notice period|"
        r"how much notice( (do you (need|have) to|must you) give)?",
        "notice_period",
        False,
    ),
    (_YOUR + "current " + _PAY_WORDS + _PAY_END, "current_ctc", False),
    (_YOUR + "(expected|desired) " + _PAY_WORDS + _PAY_END, "expected_ctc", False),
    (_YOUR + _PAY_WORDS + " expectations?" + _PAY_END, "expected_ctc", False),
    # To be checked, as the answer may depend on where the job is.
    (
        r"(are you )?(willing to relocate|open to (relocation|relocating))"
        r"( for this (role|position))?( if (necessary|needed|required))?",
        "willing_to_relocate",
        True,
    ),
    (
        _YOUR + r"total (years? of )?(work |professional )?experience( .*)?",
        "total_experience",
        True,
    ),
    (_YOUR + r"(gender|sex)( identity)?", "gender", True),
]


def prepare(
    form: Form,
    profile: Profile,
    markdown: str,
    saved: dict[str, SavedAnswer],
    has_resume_file: bool,
    patient: bool = False,
) -> tuple[dict[str, Answer], str]:
    """Return an answer for every question id, and a warning if the AI didn't help.

    `patient` raises LLMLimitError instead, if a short wait is enough.
    """
    facts = collect_facts(profile)
    keys = answer_keys(form)
    answers: dict[str, Answer] = {}
    unknown = []
    for question in form.questions:
        answer = _known_answer(question, form, profile, facts, saved, keys)
        if is_resume(question) and has_resume_file:
            answer = Answer(values=["Your resume"], status="ready")
        if answer:
            answers[question.id] = answer
            continue
        unknown.append(question)
        answers[question.id] = _unanswered(question)

    # A question that depends on another has no answer until the user gives that one.
    # If the profile lacks a fact asked for by name, the resume won't have it either.
    for_ai = [
        q
        for q in unknown
        if q.kind not in ("file", "search", "date", "other")
        and q.id.startswith("question_")
        and not follows_another(q)
        and not _asks_for_fact(q)
    ]
    if not for_ai:
        return answers, ""
    usable = {
        key: item.question
        for key, item in saved.items()
        if item.used_for in {keys[q.id][1] for q in for_ai}
    }
    try:
        suggestions = suggest_answers(form.job, for_ai, markdown, list(facts), usable)
    except LLMError as exc:
        if patient and isinstance(exc, LLMLimitError) and exc.wait:
            raise
        return answers, f"{exc} Until then, more questions than usual need you."
    for question in for_ai:
        suggestion = suggestions.get(question.id)
        if not suggestion:
            continue
        if suggestion.source in facts:
            answer = _from_fact(question, suggestion.source, facts)
        elif suggestion.source:
            item = saved[suggestion.source]
            answer = _from_saved_like(question, item, keys[question.id][1])
        elif (
            _ONLY_THE_USER.search(_text(question))
            or question.kind == "number"
            and not all(map(is_number, suggestion.answers))
        ):
            answer = None
        else:
            answer = Answer(
                values=suggestion.answers,
                status="check",
                note="Written from your resume.",
            )
        if answer:
            answers[question.id] = answer
    return answers, ""


def remember(
    form: Form,
    profile: Profile,
    submitted: dict[str, list[str]],
    saved: dict[str, SavedAnswer],
) -> dict[str, SavedAnswer]:
    """Return the saved answers updated with what the user sent for this form.

    Answers the profile already gives are left out, so they follow the profile.
    """
    facts = collect_facts(profile)
    keys = answer_keys(form)
    updated = dict(saved)
    for question in form.questions:
        if question.id in _NOT_SAVED or question.kind in ("file", "consent", "other"):
            continue
        key, used_for = keys[question.id]
        values = [value for value in submitted.get(question.id, []) if value.strip()]
        from_profile = _from_profile(question, form, profile, facts)
        if not values or (from_profile and from_profile.values == values):
            updated.pop(key, None)
        else:
            updated[key] = new_answer(question, used_for, values)
    return updated


def may_be_outdated(label: str, item: SavedAnswer, profile: Profile) -> bool:
    """Say whether a saved answer, such as pay, is older than the profile."""
    changes = bool(_CHANGES_OVER_TIME.search(label))
    return changes and item.saved_at < profile.updated_at


def check_answers(form: Form, submitted: dict[str, list[str]]) -> None:
    """Raise if an answer isn't one of the options the form offers."""
    questions = {question.id: question for question in form.questions}
    for id, values in submitted.items():
        question = questions.get(id)
        if question is None:
            raise ApplyError("This form has changed. Open the job link again.")
        if question.options and not set(values) <= set(question.options):
            raise ApplyError(f"Choose one of the options for: {question.label}")


def _known_answer(
    question: Question,
    form: Form,
    profile: Profile,
    facts: dict[str, Fact],
    saved: dict[str, SavedAnswer],
    keys: dict[str, tuple[str, str]],
) -> Answer | None:
    if question.kind == "other" or _is_consent(question):
        return Answer(status="form")
    from_profile = _from_profile(question, form, profile, facts)
    item = saved.get(keys[question.id][0])
    if question.id in _NOT_SAVED or not item or not _still_offered(question, item):
        return from_profile
    answer = Answer(values=item.values, status="ready", note="Your saved answer.")
    if from_profile and from_profile.values and from_profile.values != item.values:
        answer.status = "check"
        answer.note = f"Your profile says: {', '.join(from_profile.values)}"
    elif may_be_outdated(question.label, item, profile):
        answer.status = "check"
        answer.note = "Saved before you last changed your profile."
    elif question.kind == "long_text":
        answer.status = "check"
    return answer


def _from_profile(
    question: Question, form: Form, profile: Profile, facts: dict[str, Fact]
) -> Answer | None:
    """Return what the profile says, using fixed rules only."""
    if name := _BY_ID.get(question.id):
        values = fit(question, facts[name]) if name in facts else []
        return Answer(values=values, status="ready") if values else None
    if re.search(r"-0$", question.id):
        return _from_history(question, form, profile)
    label = plain_words(question.label)
    for wording, name, check in _BY_WORDING:
        if re.fullmatch(wording, label):
            answer = _from_fact(question, name, facts)
            if answer and not check and not _is_outdated(name, label, profile):
                answer.status, answer.note = "ready", ""
            return answer
    if mentions_company(question, form) and _WORKED_HERE.search(question.label):
        return _never_worked_here(question, form, profile)
    return None


def _is_wrong_kind(question: Question, values: list[str]) -> bool:
    return question.kind == "number" and not all(is_number(value) for value in values)


def _asks_for_fact(question: Question) -> bool:
    label = plain_words(question.label)
    return any(re.fullmatch(wording, label) for wording, _, _ in _BY_WORDING)


def _from_fact(question: Question, name: str, facts: dict[str, Fact]) -> Answer | None:
    if name not in facts or (name in _PAY and _OTHER_PAY.search(_text(question))):
        return None
    if name not in _PAY | {"gender"} and _ONLY_THE_USER.search(question.label):
        return None
    values = fit(question, facts[name])
    return values and Answer(values=values, status="check", note="From your profile.")


def _from_saved_like(
    question: Question, item: SavedAnswer, used_for: str
) -> Answer | None:
    """Use an answer the user gave to a question that means the same."""
    if item.used_for != used_for:
        return None
    values = [v for value in item.values for v in fit(question, Fact(value))]
    if len(values) != len(item.values):
        return None
    return Answer(
        values=values, status="check", note=f"You answered this for: {item.question}"
    )


def _never_worked_here(
    question: Question, form: Form, profile: Profile
) -> Answer | None:
    """Answer "Have you worked here?" with No, if no such job is on the resume."""
    if _ONLY_THE_USER.search(question.label) or question.kind != "choice":
        return None
    for job in profile.resume.experience:
        employer = plain_words(job.company)
        for name in (form.job.company_name, form.job.company):
            if plain_words(name) in employer or employer in plain_words(name):
                return None
    no = [
        option
        for option in question.options
        if re.match(r"no\b", option, re.I) or re.search(r"\bnever\b", option, re.I)
    ]
    if len(no) != 1:
        return None
    note = f"{form.job.company_name} isn't on your resume."
    return Answer(values=no, status="check", note=note)


def _from_history(question: Question, form: Form, profile: Profile) -> Answer | None:
    """Answer the form's own questions about the latest job and education."""
    id = question.id
    resume = profile.resume
    if id.endswith("--0"):
        return _from_education(question, form, profile) if resume.education else None
    if not resume.experience:
        return None
    working = is_working(profile)
    if id == "current-role-0":
        return Answer(values=question.options if working else [], status="ready")
    if id.startswith("end-") and working:
        return Answer(status="optional", note="Not needed for a current job.")
    job = resume.experience[0]
    text = job.start if id.startswith("start-") else job.end
    today = date.today()
    count = parse_month(text, today.year * 12 + today.month)
    if count is None:
        return None
    if "year" in id:
        return Answer(values=[str((count - 1) // 12)], status="ready")
    if re.fullmatch(r"\s*\d{4}\s*", text or ""):
        return None
    return Answer(values=[question.options[(count - 1) % 12]], status="ready")


def _from_education(question: Question, form: Form, profile: Profile) -> Answer | None:
    school = profile.resume.education[0]
    years = re.findall(r"\b(?:19|20)\d\d\b", school.date or "")
    degree = school.degree or ""
    value = None
    match question.id:
        case "school--0":
            return _match_school(form.job.company, school.institution)
        case "degree--0":
            value = next(
                (name for name, words in _DEGREES if re.search(words, degree, re.I)),
                None,
            )
        case "discipline--0":
            value = next(
                (
                    option
                    for option in sorted(question.options, key=len, reverse=True)
                    if re.search(rf"\b{re.escape(option)}\b", degree, re.I)
                ),
                None,
            )
        case "start-year--0" if len(years) == 2:
            value = years[0]
        case "end-year--0" if years:
            value = years[-1]
    if not value or (question.options and value not in question.options):
        return None
    note = f"Your resume says: {', '.join(x for x in (degree, school.date) if x)}"
    return Answer(values=[value], status="check", note=note)


# In this order, because "MBA" also reads as a master's degree.
_DEGREES = [
    ("Master of Business Administration (M.B.A.)", r"\bm\.?b\.?a\b"),
    ("Doctor of Philosophy (Ph.D.)", r"\bph\.?\s?d\b|doctor of philosophy"),
    ("Master's Degree", r"\bmaster|\bm\.?\s?(tech|sc|e|s|a|com|c\.?a)\b"),
    ("Bachelor's Degree", r"\bbachelor|\bb\.?\s?(tech|sc|e|s|a|com|c\.?a)\b"),
]


def _match_school(company: str, name: str) -> Answer | None:
    if found := find_school(company, name):
        return Answer(values=[found], status="ready")
    other = find_school(company, "Other")
    return other and Answer(
        values=[other],
        status="check",
        note=f"{name} isn't in Greenhouse's list under that name.",
    )


def _is_outdated(name: str, label: str, profile: Profile) -> bool:
    """Say whether a "current" job question would get a job that has ended."""
    asks_current = "current" in label and " or " not in label
    return (
        name in ("latest_employer", "latest_job_title")
        and asks_current
        and not is_working(profile)
    )


def _is_consent(question: Question) -> bool:
    if question.kind == "consent":
        return True
    # A single option leaves nothing to answer, only something to accept.
    only_accepts = len(question.options) == 1 and question.id != "current-role-0"
    return only_accepts or bool(_CONSENT.search(question.label))


def _still_offered(question: Question, item: SavedAnswer) -> bool:
    return not question.options or set(item.values) <= set(question.options)


def _unanswered(question: Question) -> Answer:
    if is_resume(question):
        note = "Upload your resume once more on the Profile page."
        return Answer(status="ask", note=note)
    note = "Add it on the Profile page to have it on every form."
    return Answer(
        status="ask" if question.required else "optional",
        note=note if question.id in _NOT_SAVED else "",
    )


def _text(question: Question) -> str:
    return f"{question.label} {question.description}"
