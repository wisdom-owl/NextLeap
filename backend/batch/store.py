"""Keep the batch of jobs to apply for, in data/batch.json."""

from collections.abc import Sequence
from contextlib import AbstractContextManager
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from backend.applications.store import Applications, load_applications
from backend.apply.filler import Problem
from backend.apply.forms import Job
from backend.apply.saved import answer_keys
from backend.apply.session import FormQuestion, PreparedForm
from backend.apply.sites import SITES
from backend.files import change_file
from backend.jobs.search import FoundJob, ListedJob
from backend.profile.words import company_key, plain_words

BATCH_PATH = Path("data/batch.json")
# As many forms as the user wants to have ready at once.
BATCH_SIZE = 10

# What NextLeap is doing with a job. What came of its form is in the applications.
Stage = Literal["waiting", "preparing", "prepared", "failed", "opening"]
Status = Literal[
    # Before the form is opened.
    *("waiting", "preparing", "needs_you", "ready", "skipped", "failed"),
    # Afterwards.
    *("opening", "open", "applied", "not_submitted", "unsure"),
]


class BatchError(Exception):
    """The batch could not be used. The message is safe to show to the user."""


class Item(BaseModel):
    job: Job
    url: str
    stage: Stage = "waiting"
    # Why and when it failed, and if that may be over by now.
    reason: str = ""
    failed_at: datetime | None = None
    is_temporary: bool = False
    # How often a nightly run tried it again.
    tries: int = 0
    form: PreparedForm | None = None
    prepared_at: datetime | None = None
    # What the user answered, by question id. The rest is as NextLeap suggested.
    given: dict[str, list[str]] = {}
    skipped: bool = False
    # Set when the user asked for this form, whatever the order and what is missing.
    wanted: bool = False
    opened: bool = False
    # What could not be filled in on the open form.
    problems: list[Problem] = []

    def values(self, question: FormQuestion) -> list[str]:
        return self.given.get(question.id, question.values)

    def answers(self) -> dict[str, list[str]]:
        """Return the answers to fill in, without what the user does on the form."""
        questions = self.form.questions if self.form else []
        return {
            q.id: self.values(q)
            for q in questions
            if q.status != "form" and q.kind != "file"
        }


class Batch(BaseModel):
    items: list[Item] = []
    # Whether the next form opens by itself.
    reviewing: bool = False
    # Until when the AI's free limit is used up.
    ai_from: datetime | None = None

    def find(self, company: str, job_id: str) -> Item:
        for item in self.items:
            if (item.job.company, item.job.id) == (company, job_id):
                return item
        raise BatchError("This job isn't in your batch. Reload the page.")


class Place(BaseModel):
    """Where a question is asked."""

    company: str
    job_id: str
    question_id: str


class SharedAnswer(BaseModel):
    places: list[Place]
    values: list[str]


class SharedQuestion(BaseModel):
    """A question asked once for every form that has it."""

    question: FormQuestion
    values: list[str]
    places: list[Place]
    companies: list[str]


class ItemView(BaseModel):
    job: Job
    url: str
    status: Status
    reason: str
    warning: str
    dealbreakers: list[str]
    problems: list[Problem]


class BatchView(BaseModel):
    items: list[ItemView]
    reviewing: bool
    ai_from: datetime | None
    # The profile changed after some forms were prepared.
    outdated: bool
    questions: list[SharedQuestion]
    checks: list[SharedQuestion]


def change_batch() -> AbstractContextManager[Batch]:
    return change_file(BATCH_PATH, Batch, BatchError)


def load_batch() -> Batch:
    with change_batch() as batch:
        return batch


def view_batch(profile_updated_at: datetime) -> BatchView:
    batch, applications = load_batch(), load_applications()
    statuses = [status_of(item, applications) for item in batch.items]
    unopened = [
        item
        for item, status in zip(batch.items, statuses, strict=True)
        if status in ("needs_you", "ready")
    ]
    return BatchView(
        items=[
            ItemView(
                job=item.job,
                url=item.url,
                status=status,
                reason=item.reason,
                warning=item.form.warning if item.form else "",
                dealbreakers=item.form.dealbreakers if item.form else [],
                problems=item.problems,
            )
            for item, status in zip(batch.items, statuses, strict=True)
        ],
        reviewing=batch.reviewing,
        ai_from=batch.ai_from,
        outdated=any(_is_outdated(item, profile_updated_at) for item in unopened),
        questions=_share(unopened, "ask"),
        checks=_share(unopened, "check"),
    )


def status_of(item: Item, applications: Applications) -> Status:
    done = applications.find(item.job.company, item.job.id)
    if done and (done.status != "not_submitted" or item.opened):
        return done.status
    if item.stage != "prepared":
        return item.stage
    if item.skipped:
        return "skipped"
    return "needs_you" if _is_missing(item) else "ready"


def add_jobs(jobs: Sequence[FoundJob]) -> None:
    """Add jobs to prepare. A finished job makes room for the new ones."""
    applications = load_applications()
    new = {(job.company, job.id) for job in jobs}
    with change_batch() as batch:
        batch.items = [
            item
            for item in batch.items
            if (item.job.company, item.job.id) not in new
            and status_of(item, applications) != "applied"
        ]
        batch.items += [
            Item(
                job=Job(**job.model_dump(include=set(Job.model_fields))),
                url=SITES[job.site].job_url(job.company, job.id),
            )
            for job in jobs
        ]


def remove_companies(keys: set[str]) -> None:
    """Remove the jobs of hidden companies whose form the user hasn't opened."""
    applications = load_applications()
    with change_batch() as batch:
        batch.items = [
            item
            for item in batch.items
            if company_key(item.job.company_name) not in keys
            or item.opened
            or item.stage == "opening"
            or applications.find(item.job.company, item.job.id)
        ]


def prepare_again(profile_updated_at: datetime) -> None:
    """Try the failed jobs again, and use the changed profile for the others."""
    applications = load_applications()
    with change_batch() as batch:
        for item in batch.items:
            status = status_of(item, applications)
            is_outdated = status in ("needs_you", "ready") and _is_outdated(
                item, profile_updated_at
            )
            if status == "failed" or is_outdated:
                item.stage, item.reason = "waiting", ""


def suggest_jobs(jobs: list[ListedJob], batch: Batch, count: int) -> list[ListedJob]:
    """Return the best jobs, one per company, as a second one would be too soon."""
    known = {(item.job.company, item.job.id) for item in batch.items}
    # A job that failed for good doesn't stand in the way of the company's others.
    taken = [i.job for i in batch.items if i.stage != "failed" or i.is_temporary]
    names = {plain_words(job.company_name) for job in taken}
    companies = {job.company for job in taken}
    best = []
    for job in jobs:
        name = plain_words(job.company_name)
        if (job.company, job.id) in known:
            continue
        if job.left_out or job.wait or job.company in companies or name in names:
            continue
        companies.add(job.company)
        names.add(name)
        best.append(job)
    return best[:count]


def try_failed_again(most_tries: int) -> list[Job]:
    """Prepare the jobs again whose problem may be over. Returns them."""
    applications = load_applications()
    again = []
    with change_batch() as batch:
        for item in batch.items:
            if (
                status_of(item, applications) == "failed"
                and item.is_temporary
                and item.tries < most_tries
            ):
                item.tries += 1
                item.stage, item.reason = "waiting", ""
                again.append(item.job)
    return again


def give_answers(shared: list[SharedAnswer]) -> None:
    with change_batch() as batch:
        for answer in shared:
            for place in answer.places:
                item = batch.find(place.company, place.job_id)
                questions = item.form.questions if item.form else []
                question = next(
                    (q for q in questions if q.id == place.question_id), None
                )
                if question is None:
                    raise BatchError("This form has changed. Reload the page.")
                if question.options and not set(answer.values) <= set(question.options):
                    raise BatchError(f"Choose one of the options for: {question.label}")
                item.given[question.id] = answer.values


def keep_answers(batch: Batch, item: Item) -> None:
    """Keep the user's answers to a form that was read again, and share what is known.

    The AI may recognise a question on one form and miss it on the next.
    """
    questions = {q.id: q for q in item.form.questions} if item.form else {}
    item.given = {
        id: values
        for id, values in item.given.items()
        if (question := questions.get(id))
        and (not question.options or set(values) <= set(question.options))
    }
    for other in batch.items:
        if other is not item and other.form and item.form:
            _copy_known(other, item)
            _copy_known(item, other)


def _copy_known(source: Item, target: Item) -> None:
    """Answer what is still open on one form as on the other."""
    known = {
        key: question
        for question, key in _keys(source)
        if question.status in ("ask", "check") and any(source.values(question))
    }
    for question, key in _keys(target):
        same = known.get(key)
        if not same or question.status != "ask" or any(target.values(question)):
            continue
        if same.id in source.given:
            target.given[question.id] = source.given[same.id]
        else:
            question.values, question.status = same.values, "check"
            question.note = same.note


def _is_outdated(item: Item, profile_updated_at: datetime) -> bool:
    return bool(item.prepared_at and item.prepared_at < profile_updated_at)


def _is_missing(item: Item) -> bool:
    questions = item.form.questions if item.form else []
    return any(q.status == "ask" and not any(item.values(q)) for q in questions)


def _share(items: list[Item], status: Literal["ask", "check"]) -> list[SharedQuestion]:
    """Join the questions that ask the same thing and offer the same options."""
    shared: dict[tuple, SharedQuestion] = {}
    for item in items:
        for question, key in _keys(item):
            if question.status != status:
                continue
            values = item.values(question)
            # Different drafts for the same question are checked one by one.
            entry = shared.setdefault(
                (*key, *values),
                SharedQuestion(
                    question=question, values=values, places=[], companies=[]
                ),
            )
            entry.places.append(
                Place(
                    company=item.job.company,
                    job_id=item.job.id,
                    question_id=question.id,
                )
            )
            if item.job.company_name not in entry.companies:
                entry.companies.append(item.job.company_name)
    return sorted(shared.values(), key=lambda entry: -len(entry.places))


def _keys(item: Item) -> list[tuple[FormQuestion, tuple]]:
    """Return each question with what makes it the same as one on another form."""
    if not item.form:
        return []
    keys = answer_keys(item.form.as_form())
    # The size of the box doesn't change what is asked.
    kinds = {"long_text": "text"}
    return [
        (q, (keys[q.id][0], kinds.get(q.kind, q.kind), tuple(q.options)))
        for q in item.form.questions
    ]
