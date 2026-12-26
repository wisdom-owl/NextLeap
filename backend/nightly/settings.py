"""When the nightly run is due, kept in data/nightly.json."""

from contextlib import AbstractContextManager
from datetime import date, datetime, time, timedelta
from pathlib import Path

from pydantic import BaseModel

from backend.files import change_file

SETTINGS_PATH = Path("data/nightly.json")


class NightlyError(Exception):
    """The nightly run could not be used. The message is safe to show to the user."""


class Schedule(BaseModel):
    enabled: bool = False
    # On this computer's clock.
    at: time = time(21, 0)


class CompanyUpdate(BaseModel):
    """What came of the last weekly look for new companies."""

    at: datetime
    added: int = 0
    # Set if it failed. Then the next night tries again.
    problem: str = ""


class Settings(BaseModel):
    schedule: Schedule = Schedule()
    # Nights before this are not made up for: the user had not asked for them, or
    # they were done.
    done_until: datetime | None = None
    # The last day on which it worked, and how the last try went.
    companies_updated_on: date | None = None
    company_update: CompanyUpdate | None = None

    def is_due(self, now: datetime) -> bool:
        if not self.schedule.enabled or self.done_until is None:
            return False
        return self._last_time(now) > self.done_until

    def next_time(self, now: datetime) -> datetime | None:
        if not self.schedule.enabled:
            return None
        return (
            self._on(now + timedelta(days=1)) if self._on(now) <= now else self._on(now)
        )

    def _last_time(self, now: datetime) -> datetime:
        today = self._on(now)
        return today if today <= now else self._on(now - timedelta(days=1))

    def _on(self, day: datetime) -> datetime:
        local = day.astimezone()
        return datetime.combine(local.date(), self.schedule.at).astimezone()


def change_settings() -> AbstractContextManager[Settings]:
    return change_file(SETTINGS_PATH, Settings, NightlyError)


def load_settings() -> Settings:
    with change_settings() as settings:
        return settings


def set_schedule(schedule: Schedule, now: datetime) -> None:
    with change_settings() as settings:
        settings.schedule = schedule
        settings.done_until = now
