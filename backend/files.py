"""Write files so that a crash can't leave them half-written."""

from pathlib import Path


def write_text(path: Path, text: str) -> None:
    """Write a file, replacing the old one only once the new one is complete."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)
