from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

MASTER_HEADERS = [
    "Name",
    "Organization",
    "Email",
    "LinkedIn_URL",
    "Phone",
    "Title",
    "Date_Added",
    "Source",
    "Email_Sent",
    "Email_Sent_Date",
]

DAILY_EXPORT_MAP = {
    "name": "Name",
    "title": "Title",
    "company": "Company",
    "email": "Email",
    "linkedin url": "LinkedIn URL",
    "linkedin_url": "LinkedIn URL",
}


def normalize_email(value: str) -> str:
    return (value or "").strip().lower()


def normalize_linkedin_url(value: str) -> str:
    url = (value or "").strip().lower().rstrip("/")
    if url and not url.startswith("http"):
        url = f"https://{url}"
    return url


def _dedupe_key(email: str, linkedin_url: str) -> str:
    email_key = normalize_email(email)
    if email_key:
        return f"email:{email_key}"
    url_key = normalize_linkedin_url(linkedin_url)
    if url_key:
        return f"url:{url_key}"
    return ""


def recruiter_to_master_row(
    recruiter: dict,
    source: str = "LinkedIn Search",
    date_added: str | None = None,
) -> dict:
    return {
        "Name": recruiter.get("name", ""),
        "Organization": recruiter.get("company", ""),
        "Email": recruiter.get("email", ""),
        "LinkedIn_URL": recruiter.get("linkedin_url", ""),
        "Phone": recruiter.get("phone", ""),
        "Title": recruiter.get("title", ""),
        "Date_Added": date_added or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "Source": source,
        "Email_Sent": recruiter.get("email_sent", "No"),
        "Email_Sent_Date": recruiter.get("email_sent_date", ""),
    }


def _style_master_sheet(ws, row_count: int) -> None:
    header_font = Font(name="Arial", bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", start_color="0A66C2")
    data_font = Font(name="Arial", size=11)
    col_widths = [22, 28, 30, 45, 18, 30, 20, 18, 12, 20]

    for col, header in enumerate(MASTER_HEADERS, 1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row in range(2, row_count + 1):
        for col in range(1, len(MASTER_HEADERS) + 1):
            cell = ws.cell(row=row, column=col)
            cell.font = data_font
            cell.alignment = Alignment(vertical="center", wrap_text=True)

    for i, width in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width

    ws.freeze_panes = "A2"
    if row_count > 1:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(MASTER_HEADERS))}{row_count}"


def _read_master_keys(master_path: Path) -> set[str]:
    if not master_path.exists():
        return set()

    wb = load_workbook(master_path, read_only=True, data_only=True)
    ws = wb.active
    rows = ws.iter_rows(min_row=2, values_only=True)
    keys = set()
    for row in rows:
        if not row:
            continue
        email = normalize_email(str(row[2] or ""))
        linkedin = normalize_linkedin_url(str(row[3] or ""))
        key = _dedupe_key(email, linkedin)
        if key:
            keys.add(key)
    wb.close()
    return keys


def _write_master(master_path: Path, rows: list[dict]) -> None:
    master_path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "Master Recruiters"

    for row_idx, row_data in enumerate(rows, 2):
        for col_idx, header in enumerate(MASTER_HEADERS, 1):
            ws.cell(row=row_idx, column=col_idx, value=row_data.get(header, ""))

    _style_master_sheet(ws, len(rows) + 1)
    wb.save(master_path)


def _load_master_rows(master_path: Path) -> list[dict]:
    if not master_path.exists():
        return []

    wb = load_workbook(master_path, read_only=True, data_only=True)
    ws = wb.active
    rows = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not any(row):
            continue
        rows.append({
            "Name": row[0] or "",
            "Organization": row[1] or "",
            "Email": row[2] or "",
            "LinkedIn_URL": row[3] or "",
            "Phone": row[4] or "" if len(row) > 4 else "",
            "Title": row[5] or "" if len(row) > 5 else "",
            "Date_Added": row[6] or "" if len(row) > 6 else "",
            "Source": row[7] or "" if len(row) > 7 else "",
            "Email_Sent": row[8] or "No" if len(row) > 8 else "No",
            "Email_Sent_Date": row[9] or "" if len(row) > 9 else "",
        })
    wb.close()
    return rows


def append_to_master(
    recruiters: list[dict],
    master_path: Path,
    source: str = "LinkedIn Search",
) -> dict:
    existing_rows = _load_master_rows(master_path)
    existing_keys = _read_master_keys(master_path)

    added = 0
    skipped = 0
    new_rows = list(existing_rows)

    for recruiter in recruiters:
        email = recruiter.get("email", "")
        linkedin = recruiter.get("linkedin_url", "")
        key = _dedupe_key(email, linkedin)

        if not key:
            skipped += 1
            continue
        if key in existing_keys:
            skipped += 1
            continue

        new_rows.append(recruiter_to_master_row(recruiter, source=source))
        existing_keys.add(key)
        added += 1

    if added > 0 or not master_path.exists():
        _write_master(master_path, new_rows)

    return {
        "added": added,
        "skipped": skipped,
        "total_in_master": len(new_rows),
        "master_file": str(master_path),
    }


def read_daily_export(filepath: Path) -> list[dict]:
    wb = load_workbook(filepath, read_only=True, data_only=True)
    ws = wb.active
    header_row = [str(c or "").strip() for c in next(ws.iter_rows(min_row=1, max_row=1, values_only=True))]
    header_index = {h.lower(): i for i, h in enumerate(header_row)}

    def col(name_options: list[str]) -> int | None:
        for name in name_options:
            if name.lower() in header_index:
                return header_index[name.lower()]
        return None

    name_i = col(["Name"])
    title_i = col(["Title", "Title / Position", "Position"])
    company_i = col(["Company", "Organization"])
    email_i = col(["Email"])
    linkedin_i = col(["LinkedIn URL", "LinkedIn_URL"])
    phone_i = col(["Phone"])

    recruiters = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or not any(row):
            continue
        recruiters.append({
            "name": row[name_i] if name_i is not None else "",
            "title": row[title_i] if title_i is not None else "",
            "company": row[company_i] if company_i is not None else "",
            "email": row[email_i] if email_i is not None else "",
            "linkedin_url": row[linkedin_i] if linkedin_i is not None else "",
            "phone": row[phone_i] if phone_i is not None else "",
        })
    wb.close()
    return recruiters


def get_latest_export(output_dir: Path) -> Path | None:
    files = sorted(
        output_dir.glob("recruiter_emails_*.xlsx"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return files[0] if files else None


def mark_email_sent_in_master(recruiter: dict, master_path: Path, sent_at: str) -> None:
    if not master_path.exists():
        return

    rows = _load_master_rows(master_path)
    email = normalize_email(str(recruiter.get("email", "")))
    linkedin = normalize_linkedin_url(str(recruiter.get("linkedin_url", "")))
    target_key = _dedupe_key(email, linkedin)

    updated = False
    for row in rows:
        row_key = _dedupe_key(row.get("Email", ""), row.get("LinkedIn_URL", ""))
        if row_key and row_key == target_key:
            row["Email_Sent"] = "Yes"
            row["Email_Sent_Date"] = sent_at
            updated = True
            break

    if not updated and target_key:
        new_row = recruiter_to_master_row(recruiter)
        new_row["Email_Sent"] = "Yes"
        new_row["Email_Sent_Date"] = sent_at
        rows.append(new_row)

    _write_master(master_path, rows)


def sync_latest_export_to_master(
    output_dir: Path,
    master_path: Path,
    source: str = "LinkedIn Search",
) -> dict:
    latest = get_latest_export(output_dir)
    if not latest:
        return {"error": "No daily export files found in output/", "added": 0, "skipped": 0}

    recruiters = read_daily_export(latest)
    stats = append_to_master(recruiters, master_path, source=source)
    stats["source_file"] = str(latest)
    return stats