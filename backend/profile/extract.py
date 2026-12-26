"""Turn a resume PDF into Markdown.

Usage: python -m backend.profile.extract resume.pdf [-o data/resume.md]
"""

import argparse
import sys
from pathlib import Path

import pymupdf
import pymupdf4llm

DEFAULT_OUTPUT = Path("data/resume.md")


class ExtractionError(Exception):
    """The PDF could not be read. The message is safe to show to the user."""


def extract_pdf(path: str | Path) -> str:
    """Return the PDF's text as Markdown, including the URLs behind its links."""
    with _open_pdf(Path(path)) as doc:
        markdown = pymupdf4llm.to_markdown(doc, use_ocr=False).strip()
        return _append_missing_links(markdown, doc) + "\n"


def _open_pdf(path: Path) -> pymupdf.Document:
    """Open a PDF that has readable text, or raise ExtractionError."""
    if not path.is_file():
        raise ExtractionError(f"File not found: {path}")
    try:
        # Given a path, PyMuPDF keeps a broken file locked on Windows.
        doc = pymupdf.open(stream=path.read_bytes(), filetype="pdf")
    except pymupdf.FileDataError as exc:
        raise ExtractionError(f"{path.name} is not a readable PDF.") from exc

    problem = _find_problem(doc)
    if problem:
        doc.close()
        raise ExtractionError(f"{path.name} {problem}")
    return doc


def _find_problem(doc: pymupdf.Document) -> str | None:
    """Say why the document can't be extracted, or return None if it can."""
    # PyMuPDF also opens images, plain text and other formats.
    if not doc.is_pdf:
        return "is not a readable PDF."
    if doc.needs_pass:
        return "is password-protected. Save a copy without a password."
    if not any(page.get_text().strip() for page in doc):
        return (
            "has no readable text. It may be a scan; "
            "export the resume as a PDF from Word or your editor instead."
        )
    return None


def _append_missing_links(markdown: str, doc: pymupdf.Document) -> str:
    """Add a Links section for any URL the converter did not keep inline."""
    urls = dict.fromkeys(
        link["uri"] for page in doc for link in page.get_links() if link.get("uri")
    )
    # Match the whole link target: one URL can be the start of another.
    missing = [url for url in urls if f"]({url})" not in markdown]
    if not missing:
        return markdown
    return f"{markdown}\n\n## Links\n\n" + "\n".join(f"- {url}" for url in missing)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Turn a resume PDF into Markdown.")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("-o", "--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)

    try:
        markdown = extract_pdf(args.pdf)
    except ExtractionError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(markdown, encoding="utf-8")
    print(f"Saved {args.output} ({len(markdown)} characters)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
