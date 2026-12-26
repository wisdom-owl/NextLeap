"""Prepare the forms of a batch, and open them one after another for the user."""

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from backend.applications.repeat import RepeatError
from backend.applications.store import ApplicationsError, load_applications
from backend.apply.forms import ApplyError, TemporaryError
from backend.apply.session import FormChangedError, open_form, prepare_form
from backend.batch.store import (
    Batch,
    Item,
    change_batch,
    keep_answers,
    status_of,
)
from backend.llm.client import LLMLimitError
from backend.profile.build import PROFILE_PATH, ProfileError, load_profile
from backend.profile.schema import Profile

_log = logging.getLogger(__name__)
_LOOK_AGAIN_SECONDS = 1.5
_EXPECTED = (ApplyError, ApplicationsError, ProfileError, RepeatError)


def start_workers() -> None:
    """Work on the batch for as long as the app runs, starting where it stopped."""
    with change_batch() as batch:
        # Windows only open by themselves after the user says so.
        batch.reviewing = False
        for item in batch.items:
            item.wanted = False
            if item.stage == "preparing":
                item.stage = "waiting"
            elif item.stage == "opening":
                item.stage = "prepared"
    # Apart, so that a form can be reviewed while others are prepared.
    for step in (prepare_next, open_next):
        threading.Thread(target=_repeat, args=(step,), daemon=True).start()


def prepare_next() -> bool:
    """Prepare the next waiting job. Returns False if there is nothing to do now."""
    now = datetime.now(UTC)
    with change_batch() as batch:
        if batch.ai_from and batch.ai_from > now:
            return False
        batch.ai_from = None
        item = next((item for item in batch.items if item.stage == "waiting"), None)
        if item is None:
            return False
        item.stage = "preparing"
    job = item.job
    try:
        form = prepare_form(job.site, job.company, job.id, _profile(), patient=True)
    except LLMLimitError as exc:
        with change_batch() as batch:
            batch.ai_from = now + timedelta(seconds=exc.wait or 60)
            if item := _find(batch, item):
                item.stage = "waiting"
        return False
    except Exception as exc:
        _fail(item, exc)
        return True
    with change_batch() as batch:
        # The user may have removed the job in the meantime.
        if item := _find(batch, item):
            item.form, item.job, item.url = form, form.job, form.url
            item.stage, item.reason, item.tries = "prepared", "", 0
            # When it was started, as the profile may have changed since.
            item.prepared_at = now
            keep_answers(batch, item)
    return True


def open_next() -> bool:
    """Open the next form, if no other is open. Returns False if there is none."""
    applications = load_applications()
    if any(done.status == "open" for done in applications.applications):
        return False
    with change_batch() as batch:
        # A form the user asked for comes first.
        wanted = [item for item in batch.items if item.wanted]
        ready = [i for i in batch.items if status_of(i, applications) == "ready"]
        # The user's time goes to the better chances first.
        ready.sort(key=lambda item: bool(item.form and item.form.dealbreakers))
        choice = wanted or (ready if batch.reviewing else [])
        if not choice:
            still_preparing = any(
                item.stage in ("waiting", "preparing") for item in batch.items
            )
            batch.reviewing = batch.reviewing and still_preparing
            return False
        item = choice[0]
        item.wanted = False
        item.stage = "opening"
    job = item.job
    try:
        result = open_form(
            job.site,
            job.company,
            job.id,
            _profile(),
            item.answers(),
            prepared=item.form,
        )
    except FormChangedError:
        with change_batch() as batch:
            if item := _find(batch, item):
                item.stage = "waiting"
        return True
    except Exception as exc:
        _fail(item, exc)
        return True
    with change_batch() as batch:
        if item := _find(batch, item):
            item.stage, item.opened = "prepared", True
            item.problems = result.problems
    return True


def _repeat(step: Callable[[], bool]) -> None:
    pause = threading.Event()
    while True:
        try:
            is_busy = step()
        except Exception:
            # Such as a damaged file, which the page explains.
            _log.exception("The batch could not continue")
            is_busy = False
        if not is_busy:
            pause.wait(_LOOK_AGAIN_SECONDS)


def _fail(item: Item, error: Exception) -> None:
    """Record why a job failed, so that the next one can go on."""
    if not isinstance(error, _EXPECTED):
        _log.error("A job in the batch failed", exc_info=error)
    with change_batch() as batch:
        if found := _find(batch, item):
            found.stage, found.failed_at = "failed", datetime.now(UTC)
            is_known = isinstance(error, _EXPECTED)
            found.is_temporary = isinstance(error, TemporaryError) or not is_known
            found.reason = (
                str(error) if is_known else "Something went wrong. Try again."
            )


def _find(batch: Batch, item: Item) -> Item | None:
    key = (item.job.company, item.job.id)
    return next((i for i in batch.items if (i.job.company, i.job.id) == key), None)


def _profile() -> Profile:
    profile = load_profile(PROFILE_PATH)
    if profile is None:
        raise ApplyError("Upload a resume first.")
    return profile
