from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


HEADERS = [
    "Name",
    "Title",
    "Company",
    "Location",
    "Email",
    "Email Source",
    "Confidence",
    "LinkedIn URL",
    "Alternative Emails",
]


def export_recruiters_to_excel(recruiters: list[dict], output_dir: Path) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filepath = output_dir / f"recruiter_emails_{timestamp}.xlsx"

    wb = Workbook()
    ws = wb.active
    ws.title = "Recruiter Emails"

    header_font = Font(name="Arial", bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", start_color="0A66C2")
    data_font = Font(name="Arial", size=11)

    for col, header in enumerate(HEADERS, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row_idx, recruiter in enumerate(recruiters, 2):
        alt_emails = recruiter.get("alternative_emails", [])
        if isinstance(alt_emails, list):
            alt_str = ", ".join(alt_emails)
        else:
            alt_str = str(alt_emails or "")

        row_data = [
            recruiter.get("name", ""),
            recruiter.get("title", ""),
            recruiter.get("company", ""),
            recruiter.get("location", ""),
            recruiter.get("email", ""),
            recruiter.get("email_source", ""),
            recruiter.get("confidence", ""),
            recruiter.get("linkedin_url", ""),
            alt_str,
        ]
        for col, value in enumerate(row_data, 1):
            cell = ws.cell(row=row_idx, column=col, value=value)
            cell.font = data_font
            cell.alignment = Alignment(vertical="center", wrap_text=True)

    col_widths = [22, 30, 25, 20, 30, 15, 12, 45, 35]
    for i, width in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(HEADERS))}{len(recruiters) + 1}"

    wb.save(filepath)
    return filepath