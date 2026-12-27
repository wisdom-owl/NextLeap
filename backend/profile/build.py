"""Build data/profile.json from a resume PDF.

Usage: python -m backend.profile.build resume.pdf
"""

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from backend.files import write_text
from backend.llm.client import LLMError
from backend.profile.contact import PLACEHOLDER, HiddenContact, hide_contact
from backend.profile.extract import DEFAULT_OUTPUT as MARKDOWN_PATH
from backend.profile.extract import ExtractionError, extract_pdf
from backend.profile.parser import (
    find_mismatches,
    iter_strings,
    map_strings,
    parse_resume,
)
from backend.profile.schema import Details, Personal, Profile, Resume, Search

PROFILE_PATH = Path("data/profile.json")
# Application forms ask for the file itself.
RESUME_PATH = Path("data/resume.pdf")


class ProfileError(Exception):
    """The saved profile could not be used. The message is safe to show."""


def update_from_pdf(pdf: Path, name: str | None = None) -> tuple[Profile, list[str]]:
    """Build and save the profile for a resume, keeping what the user entered.

    `name` is what the user calls the file, if the path has another name.
    """
    saved = load_profile(PROFILE_PATH)
    markdown = extract_pdf(pdf)
    content = pdf.read_bytes()
    profile, warnings = build_profile(markdown, saved)
    profile.resume_name = name or pdf.name
    save_profile(profile, PROFILE_PATH)
    MARKDOWN_PATH.write_text(markdown, encoding="utf-8")
    RESUME_PATH.write_bytes(content)
    return profile, warnings


def build_profile(markdown: str, saved: Profile | None) -> tuple[Profile, list[str]]:
    """Return the profile for a resume, and warnings the user should check.

    Details and roles come from the saved profile, if there is one.
    """
    contact = hide_contact(markdown)
    parsed = parse_resume(contact.text)

    warnings = [
        contact.restore(mismatch) for mismatch in find_mismatches(parsed, contact.text)
    ]
    personal = _personal(contact, parsed)
    if not personal.name:
        warnings.insert(0, "Your name was not found. Add it to the profile yourself.")

    now = datetime.now(UTC)
    profile = Profile(
        personal=personal,
        resume=Resume.model_validate(map_strings(parsed.model_dump(), contact.restore)),
        details=saved.details if saved else Details(),
        search=saved.search if saved else Search(),
        resume_updated_at=now,
        updated_at=now,
    )
    return profile, warnings


def load_profile(path: Path) -> Profile | None:
    """Return the saved profile, or None if there isn't one yet."""
    if not path.exists():
        return None
    try:
        return Profile.model_validate_json(path.read_text(encoding="utf-8"))
    except (ValidationError, UnicodeDecodeError) as exc:
        raise ProfileError(
            f"{path} is damaged. Fix it, or rename it to start a new profile."
        ) from exc


def load_markdown() -> str:
    """Return the text of the resume the profile was built from."""
    try:
        return MARKDOWN_PATH.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ProfileError(
            f"{MARKDOWN_PATH} is missing. Upload your resume again."
        ) from exc


def save_profile(profile: Profile, path: Path) -> None:
    write_text(path, profile.model_dump_json(indent=2) + "\n")


def _personal(contact: HiddenContact, parsed: Resume) -> Personal:
    used = {
        placeholder
        for value in iter_strings(parsed.model_dump())
        for placeholder in PLACEHOLDER.findall(value)
    }
    return Personal(
        name=contact.first("NAME"),
        email=contact.first("EMAIL"),
        phone=contact.first("PHONE"),
        # Links the AI placed on a project belong there, not here.
        links=[url for key, url in contact.all("LINK").items() if key not in used],
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a profile from a resume PDF.")
    parser.add_argument("pdf", type=Path)
    args = parser.parse_args(argv)

    try:
        _, warnings = update_from_pdf(args.pdf)
    except (ExtractionError, LLMError, ProfileError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Saved {PROFILE_PATH}")
    if warnings:
        print("Please check:")
        for warning in warnings:
            print(f"- {warning}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
