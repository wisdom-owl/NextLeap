"""Compare which kinds of jobs get replies."""

from collections.abc import Callable

from pydantic import BaseModel

from backend.applications.store import Application
from backend.profile.schema import Role
from backend.profile.titles import plain_title

# With fewer applications, a difference is mostly luck.
_ENOUGH = 10
_OTHER_ROLES = "Other roles"


class ReplyCount(BaseModel):
    name: str
    applied: int
    # Including the ones that ended with an offer or a rejection.
    interviews: int
    rejected: int
    no_reply: int


class ReplyGroup(BaseModel):
    title: str
    counts: list[ReplyCount]


def compare_replies(
    applications: list[Application], roles: list[Role]
) -> list[ReplyGroup]:
    """Count replies by role and by where the user applied, if there are enough."""
    applied = [item for item in applications if item.status == "applied"]
    if len(applied) < _ENOUGH:
        return []
    return [
        _group("Type of role", applied, lambda item: _role_of(item.title, roles)),
        _group("Where you applied", applied, _place_of),
    ]


def _group(
    title: str, applied: list[Application], name_of: Callable[[Application], str]
) -> ReplyGroup:
    named: dict[str, list[Application]] = {}
    for item in applied:
        named.setdefault(name_of(item), []).append(item)
    counts = [_count(name, items) for name, items in named.items()]
    counts.sort(key=lambda count: (count.name == _OTHER_ROLES, -count.applied))
    return ReplyGroup(title=title, counts=counts)


def _count(name: str, items: list[Application]) -> ReplyCount:
    return ReplyCount(
        name=name,
        applied=len(items),
        interviews=sum(item.interviewed for item in items),
        rejected=sum(item.reply == "rejected" for item in items),
        no_reply=sum(item.reply == "none" for item in items),
    )


def _role_of(title: str, roles: list[Role]) -> str:
    """Return the user's role that says most about a title."""
    words = set(plain_title(title).split())
    fitting = [
        (len(role_words), role.title)
        for role in roles
        for name in (role.title, *role.similar_titles)
        if (role_words := set(plain_title(name).split())) and role_words <= words
    ]
    return max(fitting, key=lambda fit: fit[0])[1] if fitting else _OTHER_ROLES


def _place_of(item: Application) -> str:
    return "Other sites" if item.elsewhere else "Forms NextLeap filled in"
