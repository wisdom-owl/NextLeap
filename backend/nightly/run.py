"""Every night: try failed jobs again, find and prepare new ones, and report.

Once a week, on the first run from Monday on, also look for new companies.
"""

import logging
import socket
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime

from backend.alerts.jobs import find_alert_jobs
from backend.applications.store import ApplicationsError, load_applications
from backend.apply.forms import Job
from backend.batch.store import (
    BATCH_SIZE,
    BatchError,
    add_jobs,
    load_batch,
    remove_companies,
    status_of,
    suggest_jobs,
    try_failed_again,
)
from backend.jobs.collect import CollectError, collect_companies, is_collecting_due
from backend.jobs.freehire import find_links
from backend.jobs.links import LinksError
from backend.jobs.search import (
    JobsError,
    find_jobs,
    hidden_keys,
    list_found,
    load_search,
)
from backend.nightly.report import (
    Report,
    Run,
    make_report,
    save_report,
    summary,
)
from backend.nightly.settings import CompanyUpdate, change_settings, load_settings
from backend.nightly.windows import notify
from backend.profile.build import PROFILE_PATH, load_profile
from backend.profile.schema import Profile

_log = logging.getLogger(__name__)
_LOOK_AGAIN_SECONDS = 10
_MOST_TRIES = 3
# The AI's limit per minute can make a batch wait, but not for this long.
_PREPARE_MINUTES = 20
# After waking up, a laptop needs a moment to be online.
_ONLINE_TRIES, _ONLINE_SECONDS = 10, 15

_wanted = threading.Event()
_busy = threading.Event()
_updating = threading.Lock()


def start_clock() -> None:
    threading.Thread(target=_watch, daemon=True).start()


def run_now() -> None:
    if not _busy.is_set():
        _wanted.set()


def is_running() -> bool:
    return _wanted.is_set() or _busy.is_set()


def run_if_due(now: datetime) -> bool:
    """Run if the user asked for it, or a night has passed since the last run."""
    if not _wanted.is_set() and not load_settings().is_due(now):
        return False
    _busy.set()
    _wanted.clear()
    try:
        # First, so that a run that breaks isn't repeated all night.
        with change_settings() as settings:
            settings.done_until = now
        profile = load_profile(PROFILE_PATH)
        if profile is None:
            return False
        _wait_for_internet()
        report = run_night(profile)
        notify("NextLeap", summary(report))
        # Apart, as it takes a while and the report shouldn't wait for it.
        threading.Thread(target=update_companies, args=(now,), daemon=True).start()
        return True
    finally:
        _busy.clear()


def run_night(profile: Profile) -> Report:
    """Do each step, even if another one fails. No form is opened here."""
    run = Run()
    for step in _STEPS:
        try:
            step(run, profile)
        except (JobsError, LinksError, BatchError, ApplicationsError) as exc:
            run.problems.append(str(exc))
        except Exception:
            _log.exception("A step of the nightly run failed")
            run.problems.append(_STEPS[step])
    now = datetime.now(UTC)
    try:
        report = make_report(run, profile, now)
    except (BatchError, ApplicationsError) as exc:
        problems = dict.fromkeys([*run.problems, str(exc)])
        report = Report(made_at=now, since=None, problems=list(problems))
    save_report(report)
    return report


def update_companies(now: datetime) -> None:
    """Add the companies that started hiring in India, if a Monday has passed."""
    today = now.astimezone().date()
    is_due = is_collecting_due(load_settings().companies_updated_on, today)
    if is_due and _updating.acquire(blocking=False):
        _update_and_release(now)


def update_companies_now() -> None:
    """Look for new companies in the background, whatever the day."""
    # Here and not in the thread, so that the page sees at once that it is going on.
    if _updating.acquire(blocking=False):
        now = datetime.now(UTC)
        threading.Thread(target=_update_and_release, args=(now,), daemon=True).start()


def is_updating_companies() -> bool:
    return _updating.locked()


def _update_and_release(now: datetime) -> None:
    try:
        update = CompanyUpdate(at=now)
        try:
            update.added = collect_companies()
        except (CollectError, JobsError) as exc:
            update.problem = str(exc)
        except Exception:
            _log.exception("The companies could not be updated")
            update.problem = "The company list could not be updated."
        with change_settings() as settings:
            settings.company_update = update
            if not update.problem:
                settings.companies_updated_on = now.astimezone().date()
    finally:
        _updating.release()


def _try_again(run: Run, profile: Profile) -> None:
    # First, so that no form of these is prepared.
    remove_companies(hidden_keys(load_search(), profile))
    run.retried = try_failed_again(_MOST_TRIES)


def _find_new_jobs(run: Run, profile: Profile) -> None:
    """Search, and fill the batch up. Without a search, old jobs may be closed."""
    before = {(job.company, job.id) for job in load_search().jobs}
    find_jobs(profile)
    batch, applications = load_batch(), load_applications()
    jobs = list_found(load_search(), applications, profile)
    run.jobs_found = sum(
        not job.left_out and (job.company, job.id) not in before for job in jobs
    )
    waiting = sum(
        status_of(item, applications)
        in ("waiting", "preparing", "needs_you", "ready", "opening")
        for item in batch.items
    )
    best = suggest_jobs(jobs, batch, max(0, BATCH_SIZE - waiting))
    add_jobs(best)
    run.added = [Job(**job.model_dump(include=set(Job.model_fields))) for job in best]


def _find_new_links(run: Run, profile: Profile) -> None:
    if problem := find_links(profile):
        run.problems.append(problem)


def _read_alerts(run: Run, profile: Profile) -> None:
    if problem := find_alert_jobs():
        run.problems.append(problem)


def _wait_for_forms(run: Run, profile: Profile) -> None:
    """Wait for the batch's own worker."""
    end = time.monotonic() + _PREPARE_MINUTES * 60
    while time.monotonic() < end:
        if all(
            item.stage not in ("waiting", "preparing") for item in load_batch().items
        ):
            return
        time.sleep(1)


# The steps in order, each with what to say if it breaks.
_STEPS: dict[Callable[[Run, Profile], None], str] = {
    _try_again: "The failed jobs could not be tried again.",
    _find_new_jobs: "The search for new jobs failed.",
    _find_new_links: "The search for link-only jobs failed.",
    _read_alerts: "The job alerts could not be read.",
    _wait_for_forms: "The forms could not be prepared.",
}


def _wait_for_internet() -> None:
    for _ in range(_ONLINE_TRIES):
        try:
            socket.create_connection(("api.lever.co", 443), timeout=5).close()
            return
        except OSError:
            time.sleep(_ONLINE_SECONDS)


def _watch() -> None:
    while True:
        try:
            run_if_due(datetime.now(UTC))
        except Exception:
            _log.exception("The nightly run failed")
        # Looks at the clock again and again, as a timer stops while a laptop sleeps.
        _wanted.wait(_LOOK_AGAIN_SECONDS)
