"""Run nights with a fake clock, practice jobs, a fake AI and fake windows."""

import logging
import os
import sys
import threading
from datetime import UTC, datetime, time, timedelta
from io import BytesIO
from time import monotonic, sleep
from unittest.mock import MagicMock

import httpx
import openpyxl
import pytest

from backend.api import app as api
from backend.api.__main__ import _PrivateFormatter
from backend.apply import web
from backend.apply.forms import TemporaryError, closed_job
from backend.batch import prepare
from backend.batch.store import BATCH_PATH, load_batch
from backend.jobs import search
from backend.jobs.collect import CollectError
from backend.jobs.search import FoundJob, JobsError
from backend.nightly import run, windows
from backend.nightly.report import Report, load_report, summary
from backend.nightly.settings import Schedule, load_settings, set_schedule
from backend.profile.build import PROFILE_PATH, load_profile

NINE = time(21, 0)
MONDAY = datetime(2026, 1, 5).astimezone()


def at(days, hour, minute=0):
    return MONDAY + timedelta(days=days, hours=hour, minutes=minute)


@pytest.fixture
def night(client, monkeypatch):
    """Everything a run needs, with the search and the notification faked."""
    notify = MagicMock()
    monkeypatch.setattr(run, "find_jobs", MagicMock())
    monkeypatch.setattr(run, "find_links", MagicMock(return_value=""))
    monkeypatch.setattr(run, "find_alert_jobs", MagicMock(return_value=""))
    monkeypatch.setattr(run, "notify", notify)
    monkeypatch.setattr(run, "_wait_for_internet", lambda: None)
    # It would go on in the background after the test.
    monkeypatch.setattr(run, "update_companies", MagicMock())

    def prepare_all(*args):
        while prepare.prepare_next():
            pass

    # The app has a thread for this.
    waits = {run._wait_for_forms: prepare_all}
    steps = {waits.get(step, step): text for step, text in run._STEPS.items()}
    monkeypatch.setattr(run, "_STEPS", steps)
    yield notify
    run._wanted.clear()


def run_night():
    return run.run_night(load_profile(PROFILE_PATH))


def names(lines):
    return [line.company for line in lines]


def test_runs_once_at_the_set_time_every_night(night):
    set_schedule(Schedule(enabled=True, at=NINE), at(0, 12))
    times = [at(0, 20, 59), at(0, 21), at(0, 21, 1), at(1, 8), at(1, 21, 0)]
    assert [run.run_if_due(moment) for moment in times] == [
        *(False, True, False, False, True)
    ]
    assert night.call_count == 2


def test_missed_nights_are_made_up_for_once(night):
    set_schedule(Schedule(enabled=True, at=NINE), at(0, 12))
    assert run.run_if_due(at(4, 9))
    assert not run.run_if_due(at(4, 9, 1))
    assert run.run_if_due(at(4, 21))


def test_a_changed_time_starts_from_now(night):
    set_schedule(Schedule(enabled=True, at=NINE), at(0, 12))
    set_schedule(Schedule(enabled=True, at=time(8, 0)), at(0, 12))
    assert not run.run_if_due(at(0, 12, 1))
    assert load_settings().next_time(at(0, 12)) == at(1, 8)
    assert run.run_if_due(at(1, 8))


def test_is_off_until_the_user_turns_it_on(night, client):
    assert not run.run_if_due(at(9, 21))
    view = client.get("/api/nightly").json()
    assert view["schedule"] == {"enabled": False, "at": "21:00:00"}
    assert view["next_run"] is None


def test_run_now(night, client):
    assert client.post("/api/nightly/run").json()["running"]
    assert run.run_if_due(at(0, 12))
    view = client.get("/api/nightly").json()
    assert not view["running"]
    assert len(view["reports"]) == 1


def test_a_second_press_does_not_start_another_run(night, monkeypatch):
    monkeypatch.setattr(run, "_wait_for_internet", run.run_now)
    run.run_now()
    assert run.run_if_due(at(0, 12))
    assert not run.run_if_due(at(0, 12, 1))


def test_prepares_new_jobs_and_opens_none(night, world):
    report = run_night()
    assert sorted(names(report.prepared)) == ["acorn", "birch", "cedar"]
    assert (report.ready, report.needs_you, report.still_preparing) == (0, 3, 0)
    assert report.questions == ["Notice period?"]
    assert "Notice period" in report.missing_details
    assert world.tasks == []
    assert not load_batch().reviewing


def test_the_batch_is_filled_up_to_its_size(night, monkeypatch):
    monkeypatch.setattr(run, "BATCH_SIZE", 2)
    assert len(run_night().prepared) == 2
    assert run_night().prepared == []
    assert len(load_batch().items) == 2


def test_only_problems_that_may_pass_are_tried_again_three_times(night, world):
    world.form_errors = {"acorn": TemporaryError("No internet."), "birch": closed_job()}
    first = run_night()
    assert sorted(names(first.not_applied)) == ["acorn", "birch"]
    assert first.tried_again == 0

    for _ in range(3):
        again = run_night()
        assert again.tried_again == 1
        assert [line.why for line in again.not_applied] == ["No internet."]
    last = run_night()
    assert (last.tried_again, last.not_applied) == (0, [])


def test_a_job_that_works_again(night, world):
    world.form_errors = {"acorn": TemporaryError("No internet.")}
    run_night()
    world.form_errors = {}
    report = run_night()
    assert names(report.worked_again) == ["acorn"]
    assert report.not_applied == []


def test_a_job_that_failed_for_good_leaves_room_for_the_company(night, world):
    world.form_errors = {"acorn": closed_job()}
    run_night()
    world.form_errors = {}
    with search.change_search() as saved:
        other = saved.jobs[0].model_copy(update={"id": "2"})
        saved.jobs.append(other)
    assert [line.job_id for line in run_night().prepared] == ["2"]


def test_reports_each_result_once(night, world, client):
    run_night()
    for company, status in {
        "acorn": "applied",
        "birch": "not_submitted",
        "cedar": "unsure",
    }.items():
        client.put(f"/api/batch/{company}/1/open")
        prepare.open_next()
        world.close(company, status)
    report = run_night()
    assert names(report.applied) == ["acorn"]
    assert names(report.not_applied) == ["birch"]
    assert "without submitting" in report.not_applied[0].why
    assert names(report.unsure) == ["cedar"]
    # Closing the form was the user's decision, so it isn't prepared again.
    assert len(world.tasks) == 3

    later = run_night()
    assert later.applied + later.not_applied + later.unsure == []
    client.put("/api/applications/cedar/1", json={"status": "applied"})
    assert names(run_night().applied) == ["cedar"]


def test_a_failing_search_does_not_stop_the_rest(night, world, monkeypatch):
    world.form_errors = {"acorn": TemporaryError("No internet.")}
    run_night()
    world.form_errors = {}
    monkeypatch.setattr(run, "find_jobs", MagicMock(side_effect=JobsError("No roles.")))
    report = run_night()
    assert report.problems == ["No roles."]
    assert names(report.worked_again) == ["acorn"]

    monkeypatch.setattr(run, "find_jobs", MagicMock(side_effect=KeyError("secret")))
    assert run_night().problems == ["The search for new jobs failed."]


def test_a_failing_search_for_links_is_reported(night, monkeypatch):
    monkeypatch.setattr(run, "find_links", MagicMock(return_value="It is down."))
    assert run_night().problems == ["It is down."]


def test_a_failing_inbox_is_reported(night, monkeypatch):
    monkeypatch.setattr(run, "find_alert_jobs", MagicMock(return_value="Refused."))
    assert run_night().problems == ["Refused."]


def test_a_damaged_batch_is_reported(night):
    BATCH_PATH.write_text("{", encoding="utf-8")
    [problem] = run_night().problems
    assert "damaged" in problem


def test_looks_for_new_companies_once_a_week(client, monkeypatch):
    collect = MagicMock(side_effect=CollectError("No list."))
    monkeypatch.setattr(run, "collect_companies", collect)
    monday = datetime(2027, 1, 4, 21).astimezone()

    def update(days):
        run.update_companies(monday + timedelta(days=days))
        return client.get("/api/nightly").json()["company_update"]

    assert update(0)["problem"] == "No list."
    # It failed, so the next night tries again.
    collect.side_effect = KeyError("secret")
    assert update(1)["problem"] == "The company list could not be updated."
    collect.side_effect = None
    collect.return_value = 12
    assert (update(2)["added"], update(2)["problem"]) == (12, "")
    update(6)
    assert collect.call_count == 3
    update(7)
    assert collect.call_count == 4


def test_looks_for_new_companies_when_asked(client, monkeypatch):
    go_on = threading.Event()

    def collect():
        assert go_on.wait(5)
        return 7

    collect = MagicMock(side_effect=collect)
    monkeypatch.setattr(run, "collect_companies", collect)
    assert client.get("/api/nightly").json()["updating_companies"] is False
    assert client.post("/api/nightly/companies").json()["updating_companies"] is True
    # A second click changes nothing.
    client.post("/api/nightly/companies")
    go_on.set()
    for _ in range(100):
        view = client.get("/api/nightly").json()
        if not view["updating_companies"]:
            break
        sleep(0.05)
    assert view["company_update"]["added"] == 7
    assert view["updating_companies"] is False
    assert collect.call_count == 1


def test_the_report_does_not_wait_for_the_companies(night):
    run.run_now()
    assert run.run_if_due(at(0, 12))
    run.update_companies.assert_called_once_with(at(0, 12))


def test_prepares_no_form_at_the_current_employer(night, client):
    profile = load_profile(PROFILE_PATH)
    # Added before the user started to work there.
    client.post("/api/batch", json=[{"company": "birch", "id": "1"}])
    profile.resume.experience[0].company = "Birch Limited"
    report = run.run_night(profile)
    assert sorted(names(report.prepared)) == ["acorn", "cedar"]
    assert "birch" not in {item.job.company for item in load_batch().items}


def test_counts_new_jobs(night, monkeypatch):
    def find(profile):
        with search.change_search() as saved:
            new = FoundJob(
                company="dune",
                id="1",
                company_name="Dune",
                title="Engineer",
                location="Pune",
                posted=datetime.now(UTC),
            )
            saved.jobs += [new, new.model_copy(update={"id": "2", "left_out": "role"})]

    monkeypatch.setattr(run, "find_jobs", find)
    assert run_night().jobs_found == 1


def test_reports_are_kept_and_downloaded(night, client):
    report = run_night()
    [entry] = client.get("/api/nightly").json()["reports"]
    assert load_report(entry["name"]) == report
    assert client.get(f"/api/reports/{entry['name']}").json()["needs_you"] == 3
    file = client.get(f"/api/reports/{entry['name']}/excel").content
    rows = list(openpyxl.load_workbook(BytesIO(file)).active.values)
    assert [row[0] for row in rows] == ["Result", *["Prepared"] * 3]


@pytest.mark.parametrize("name", ["2020-01-01-000000", "profile", "..%5Cprofile"])
def test_only_reports_can_be_read(client, name):
    assert client.get(f"/api/reports/{name}").status_code in (404, 422)


def test_summary():
    report = Report(made_at=MONDAY, since=None, ready=1, questions=["Pay?", "Visa?"])
    assert summary(report) == "0 applied, 1 form ready, 2 questions for you"


def test_a_site_that_is_down_is_not_a_closed_job(monkeypatch):
    answers = MagicMock(return_value=httpx.Response(503))
    monkeypatch.setattr(web._client, "request", answers)
    with pytest.raises(TemporaryError, match="has a problem now"):
        web.get("https://jobs.example/1")
    assert answers.call_count == 2


def test_requests_to_a_strict_site_are_spaced(monkeypatch):
    answers = MagicMock(return_value=httpx.Response(200))
    monkeypatch.setattr(web._client, "request", answers)
    monkeypatch.setattr(web, "_SPACING", {"strict.example": 0.1})
    started = monotonic()
    for _ in range(3):
        web.get("https://strict.example/1")
    assert monotonic() - started >= 0.2


def test_the_log_leaves_out_what_an_error_says():
    answer = "expected pay: 12"
    try:
        raise ValueError(answer)
    except ValueError:
        record = logging.LogRecord(
            "nextleap", logging.ERROR, "", 0, "Failed", None, sys.exc_info()
        )
    text = _PrivateFormatter().format(record)
    assert "ValueError" in text
    assert answer not in text


def test_stop(client, monkeypatch):
    stop = MagicMock()
    monkeypatch.setattr(api.app.state, "stop", stop, raising=False)
    assert client.post("/api/stop").json() is True
    stop.assert_called_once()


@pytest.mark.skipif(os.name != "nt", reason="needs Windows")
@pytest.mark.parametrize("script", [windows._ADD_SHORTCUT, windows._NOTIFY])
def test_windows_can_read_the_scripts(script):
    # Without running them, as that would show a notification.
    check = "[void][ScriptBlock]::Create($env:NL_SCRIPT)"
    assert windows._run_powershell(check, NL_SCRIPT=script)


@pytest.mark.skipif(os.name != "nt", reason="needs Windows")
def test_shortcut_is_added_and_removed(client, monkeypatch, tmp_path):
    folder = tmp_path / "Microsoft/Windows/Start Menu/Programs/Startup"
    folder.mkdir(parents=True)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    for wanted in (True, False):
        answer = client.put("/api/nightly/windows", json={"wanted": wanted}).json()
        assert answer["starts_with_windows"] is wanted
        assert bool(list(folder.iterdir())) is wanted
    windows.start_with_windows(False)
