"""Stop the user from applying to the same company too often."""

from datetime import date, timedelta

from backend.applications.store import Application, Applications
from backend.profile.schema import Role
from backend.profile.titles import main_title
from backend.profile.words import plain_words


class RepeatError(Exception):
    """The user applied here before. The message is safe to show."""

    def __init__(self, message: str, can_continue: bool) -> None:
        super().__init__(message)
        self.can_continue = can_continue


def check_same_job(saved: Applications, company: str, job_id: str) -> None:
    """Raise if the user already applied to this job, or has its form open."""
    item = saved.find(company, job_id)
    if item is None or item.status == "not_submitted":
        return
    if item.status == "open":
        message = "This form is already open in an Edge window. Finish or close it."
    elif item.status == "applied":
        message = f"You already applied to this job on {_show(_day(item))}."
    else:
        message = (
            f"You may have applied to this job on {_show(_day(item))}. "
            "Set its status on the Applications page first."
        )
    raise RepeatError(message, can_continue=False)


def check_company(
    saved: Applications,
    company: str,
    company_name: str,
    title: str,
    roles: list[Role],
    today: date,
) -> None:
    """Raise if the user applied to this company too recently."""
    waits = []
    for item in saved.applications:
        same_company = item.company == company or (
            plain_words(item.company_name) == plain_words(company_name)
        )
        if not same_company or item.status not in ("applied", "unsure"):
            continue
        same_role = is_similar(item.title, title, roles)
        limits = saved.limits
        days = limits.same_role_days if same_role else limits.other_role_days
        waits.append((_day(item) + timedelta(days=days), item, same_role))
    if not waits:
        return
    again, item, same_role = max(waits, key=lambda wait: wait[0])
    if today >= again:
        return
    verb = "applied" if item.status == "applied" else "may have applied"
    kind = "a similar role" if same_role else "another role"
    raise RepeatError(
        f"You {verb} for {kind} at {item.company_name} on {_show(_day(item))}: "
        f"{item.title}. You planned to wait until {_show(again)}.",
        can_continue=True,
    )


def is_similar(title: str, other: str, roles: list[Role]) -> bool:
    """Say whether two job titles mean the same kind of work."""
    pair = {main_title(title), main_title(other)}
    if len(pair) == 1:
        return True
    return any(
        pair <= {main_title(name) for name in (role.title, *role.similar_titles)}
        for role in roles
    )


def _day(item: Application) -> date:
    return item.date.astimezone().date()


def _show(day: date) -> str:
    return f"{day.day} {day:%b %Y}"
