"""Write the list of jobs as an Excel file."""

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
_COLUMNS = {
    "Company": 24,
    "Role": 44,
    "Location": 28,
    "Status": 16,
    "Date": 14,
    "Link": 60,
}


def to_excel(applications: list[Application]) -> bytes:
    """Return an Excel file with one row for each job, newest first."""
    book = Workbook()
    sheet = book.active
    sheet.title = "Applications"
    sheet.append(list(_COLUMNS))
    for cell, width in zip(sheet[1], _COLUMNS.values(), strict=True):
        cell.font = Font(bold=True)
        sheet.column_dimensions[cell.column_letter].width = width

    newest_first = sorted(applications, key=lambda item: item.date, reverse=True)
    for row, item in enumerate(newest_first, 2):
        _write(sheet.cell(row, 1), item.company_name)
        _write(sheet.cell(row, 2), item.title)
        _write(sheet.cell(row, 3), item.location)
        _write(sheet.cell(row, 4), STATUS_NAMES[item.status])
        day = sheet.cell(row, 5, item.date.astimezone().date())
        day.number_format = "d mmm yyyy"
        _write(sheet.cell(row, 6), item.url)
        sheet.cell(row, 6).hyperlink = item.url
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    file = BytesIO()
    book.save(file)
    return file.getvalue()


def _write(cell: Cell, text: str) -> None:
    cell.value = ILLEGAL_CHARACTERS_RE.sub("", text)
    # Text from a job post could start with "=", and must not run as a formula.
    cell.data_type = "s"
