"""Write lists of jobs as Excel files."""

from collections.abc import Iterable
from datetime import datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, Cell
from openpyxl.styles import Font

from backend.applications.store import Application

STATUS_NAMES = {
    "open": "Form open",
    "applied": "Applied",
    "not_submitted": "Not submitted",
    "unsure": "Not sure",
}
REPLY_NAMES = {
    "none": "No reply yet",
    "interview": "Interview",
    "offer": "Offer",
    "rejected": "Rejected",
}
_COLUMNS = {
    "Company": 24,
    "Role": 44,
    "Location": 28,
    "Status": 16,
    "Reply": 16,
    "Date": 14,
    "Link": 60,
}


def to_excel(applications: list[Application]) -> bytes:
    """Return an Excel file with one row for each job, newest first."""
    newest_first = sorted(applications, key=lambda item: item.date, reverse=True)
    rows = (
        [
            item.company_name,
            item.title,
            item.location,
            STATUS_NAMES[item.status],
            REPLY_NAMES[item.reply] if item.status == "applied" else "",
            item.date,
            item.url,
        ]
        for item in newest_first
    )
    return write_table("Applications", _COLUMNS, rows)


def write_table(
    title: str, columns: dict[str, int], rows: Iterable[list[str | datetime]]
) -> bytes:
    """Return an Excel file. `columns` holds the width of each column by its name.

    A column called Link becomes clickable.
    """
    book = Workbook()
    sheet = book.active
    sheet.title = title
    sheet.append(list(columns))
    for cell, width in zip(sheet[1], columns.values(), strict=True):
        cell.font = Font(bold=True)
        sheet.column_dimensions[cell.column_letter].width = width

    for number, row in enumerate(rows, 2):
        for column, (name, value) in enumerate(zip(columns, row, strict=True), 1):
            cell = sheet.cell(number, column)
            if isinstance(value, datetime):
                cell.value = value.astimezone().date()
                cell.number_format = "d mmm yyyy"
                continue
            _write(cell, value)
            if name == "Link" and value:
                cell.hyperlink = value
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    file = BytesIO()
    book.save(file)
    return file.getvalue()


def _write(cell: Cell, text: str) -> None:
    cell.value = ILLEGAL_CHARACTERS_RE.sub("", text)
    # Text from a job post could start with "=", and must not run as a formula.
    cell.data_type = "s"
