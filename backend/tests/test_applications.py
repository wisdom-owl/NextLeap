from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from io import BytesIO

import pytest
from openpyxl import load_workbook

from backend.applications import store
from backend.applications.excel import to_excel
from backend.applications.repeat import (
    RepeatError,
    check_company,
    check_same_job,
    is_similar,
)
from backend.applications.replies import compare_replies
from backend.applications.store import (
    Application,
    Applications,
    ApplicationsError,
    Limits,
    add_application,
    close_window,
    confirm_applied,
    hold_window,
    load_applications,
    set_limits,
    set_reply,
    set_status,
)
from backend.profile.schema import Role

APPLIED = date(2026, 3, 1)


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def job(job_id="1", status="open", title="Backend Engineer", company="acorn"):
    return Application(
        company=company,
        job_id=job_id,
        company_name=company.title(),
        title=title,
        location="Pune",
        url="https://example.com",
        status=status,
        date=datetime(APPLIED.year, APPLIED.month, APPLIED.day, 12).astimezone(),
    )


def statuses():
    return [item.status for item in load_applications().applications]


def test_form_is_open_while_its_window_is(folder):
    with hold_window("acorn", "1"):
        add_application(job())
        assert statuses() == ["open"]
        with (
            pytest.raises(ApplicationsError, match="already open"),
            hold_window("acorn", "1"),
        ):
            pass
        close_window("acorn", "1", "not_submitted")
    assert statuses() == ["not_submitted"]


def test_lost_window_is_never_assumed_applied():
    add_application(job())
    assert statuses() == ["unsure"]
    set_status("acorn", "1", "applied")
    assert statuses() == ["applied"]


def test_confirmation_is_kept_when_the_window_closes():
    with hold_window("acorn", "1"):
        add_application(job())
        confirm_applied("acorn", "1")
        close_window("acorn", "1", "not_submitted")
    saved = load_applications().applications[0]
    assert saved.status == "applied"
    assert saved.date.date() > APPLIED


def test_second_attempt_replaces_the_first():
    add_application(job(status="not_submitted"))
    add_application(job("2", status="not_submitted"))
    add_application(job(status="applied"))
    assert statuses() == ["not_submitted", "applied"]


def test_windows_saving_at_once_lose_nothing():
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda n: add_application(job(str(n), "applied")), range(20)))
    assert len(load_applications().applications) == 20


def test_explains_missing_job_and_damaged_list():
    with pytest.raises(ApplicationsError, match="isn't in your list"):
        set_status("acorn", "9", "applied")
    store.APPLICATIONS_PATH.write_text("{oops", encoding="utf-8")
    with pytest.raises(ApplicationsError, match="damaged"):
        load_applications()
    assert store.APPLICATIONS_PATH.read_text(encoding="utf-8") == "{oops"


def test_reply_is_saved_and_remembers_the_interview():
    add_application(job(status="applied"))

    def after(reply):
        set_reply("acorn", "1", reply)
        item = load_applications().applications[0]
        return item.reply, item.interviewed

    assert after("rejected") == ("rejected", False)
    assert after("interview") == ("interview", True)
    assert after("rejected") == ("rejected", True)
    assert after("offer") == ("offer", True)
    assert after("none") == ("none", False)


def test_only_a_job_that_was_applied_for_gets_a_reply():
    add_application(job(status="not_submitted"))
    for job_id in ("1", "9"):
        with pytest.raises(ApplicationsError, match="Reload"):
            set_reply("acorn", job_id, "interview")


def test_applications_saved_before_replies_existed():
    old = job(status="applied").model_dump_json(
        exclude={"reply", "interviewed", "elsewhere"}
    )
    store.APPLICATIONS_PATH.parent.mkdir(exist_ok=True)
    store.APPLICATIONS_PATH.write_text(f'{{"applications": [{old}]}}', encoding="utf-8")
    assert load_applications().applications[0].reply == "none"


def test_compares_replies_by_role_and_place():
    roles = [
        Role(title="Software Engineer", added_by="you"),
        Role(
            title="Backend Developer",
            similar_titles=["Python Developer"],
            added_by="you",
        ),
    ]
    jobs = [job(str(n), "applied", "SDE II, Payments") for n in range(6)]
    jobs += [job(f"b{n}", "applied", "Senior Python Developer") for n in range(3)]
    jobs += [job("x", "applied", "Data Analyst"), job("y", "not_submitted")]
    jobs[0].reply, jobs[0].interviewed = "rejected", True
    jobs[6].reply, jobs[6].interviewed = "interview", True
    jobs[7].reply = "rejected"
    jobs[7].elsewhere = True
    by_role, by_place = compare_replies(jobs, roles)
    assert [tuple(dict(count).values()) for count in by_role.counts] == [
        ("Software Engineer", 6, 1, 1, 5),
        ("Backend Developer", 3, 1, 1, 1),
        ("Other roles", 1, 0, 0, 1),
    ]
    assert [(count.name, count.applied) for count in by_place.counts] == [
        ("Forms NextLeap filled in", 9),
        ("Other sites", 1),
    ]


def test_too_few_applications_are_not_compared():
    jobs = [job(str(n), "applied") for n in range(9)]
    assert compare_replies([*jobs, job("x", "unsure")], []) == []


def test_limits_are_saved():
    set_limits(Limits(same_role_days=90, other_role_days=0))
    assert load_applications().limits.same_role_days == 90


@pytest.mark.parametrize(
    ("status", "message"),
    [
        ("applied", "already applied to this job on 1 Mar 2026"),
        ("unsure", "may have applied to this job on 1 Mar 2026"),
        ("open", "already open"),
    ],
)
def test_same_job_is_never_repeated(status, message):
    saved = Applications(applications=[job(status=status)])
    with pytest.raises(RepeatError, match=message) as error:
        check_same_job(saved, "acorn", "1")
    assert not error.value.can_continue
    check_same_job(saved, "acorn", "2")


def test_form_that_was_not_submitted_blocks_nothing():
    saved = Applications(applications=[job(status="not_submitted")])
    check_same_job(saved, "acorn", "1")
    check_company(saved, "acorn", "Acorn", "Backend Engineer", [], APPLIED)


@pytest.mark.parametrize("status", ["applied", "unsure"])
@pytest.mark.parametrize(
    ("title", "days"), [("Senior Backend Developer", 60), ("Data Analyst", 30)]
)
def test_same_company_has_to_wait(status, title, days):
    saved = Applications(applications=[job(status=status)])

    def check(after, company="acorn", name="Acorn"):
        today = APPLIED + timedelta(days=after)
        check_company(saved, company, name, title, [], today)

    with pytest.raises(RepeatError, match="1 Mar 2026") as error:
        check(days - 1)
    assert error.value.can_continue
    check(days)
    check(0, "birch", "Birch")
    with pytest.raises(RepeatError):
        check(0, "acorn-india", "ACORN")


def test_the_longest_wait_counts():
    jobs = [job("1", "applied"), job("2", "applied", "Data Analyst")]
    saved = Applications(applications=jobs)
    today = APPLIED + timedelta(days=45)
    with pytest.raises(RepeatError, match="until 30 Apr 2026"):
        check_company(saved, "acorn", "Acorn", "Backend Engineer", [], today)


@pytest.mark.parametrize(
    ("first", "second", "similar"),
    [
        ("Software Engineer II, Payments", "Senior Software Engineer (Growth)", True),
        ("SDE 2", "Software Engineer - Pune", True),
        ("Back-end Developer", "Backend Engineer", True),
        ("Machine Learning Engineer (L3)", "ML Engineer", True),
        ("Backend Engineer", "Frontend Engineer", False),
        ("Lead", "Data Analyst", False),
    ],
)
def test_similar_titles(first, second, similar):
    role = Role(
        title="Machine Learning Engineer",
        similar_titles=["ML Engineer"],
        added_by="you",
    )
    assert is_similar(first, second, [role]) is similar


def test_excel_file():
    older, newer = job("1", "applied"), job("2", "unsure", '=HYPERLINK("x")')
    newer.date += timedelta(days=1)
    newer.location = "Pune\x07"
    sheet = load_workbook(BytesIO(to_excel([older, newer]))).active
    rows = list(sheet.iter_rows(values_only=True))
    assert rows[0] == (
        *("Company", "Role", "Location", "Status", "Reply", "Date", "Link"),
    )
    assert rows[1][:4] == ("Acorn", '=HYPERLINK("x")', "Pune", "Not sure")
    assert sheet["B2"].data_type == "s"
    assert not rows[1][4]
    assert rows[2][3:5] == ("Applied", "No reply yet")
    assert rows[2][5].date() == APPLIED
