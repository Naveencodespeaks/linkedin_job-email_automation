import json
from datetime import datetime
from pathlib import Path

from linkedin.master_tracker import _dedupe_key, normalize_email, normalize_linkedin_url

SENT_FILE_NAME = "sent_recipients.json"


def _sent_file_path(data_dir: Path) -> Path:
    return data_dir / SENT_FILE_NAME


def _load_sent_data(data_dir: Path) -> dict:
    path = _sent_file_path(data_dir)
    if not path.exists():
        return {}
    try:
        with open(path, "r") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def _save_sent_data(data_dir: Path, data: dict) -> None:
    path = _sent_file_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)


def get_recipient_key(recruiter: dict) -> str:
    return _dedupe_key(
        recruiter.get("email", ""),
        recruiter.get("linkedin_url", ""),
    )


def is_already_sent(recruiter: dict, data_dir: Path) -> bool:
    key = get_recipient_key(recruiter)
    if not key:
        return False
    data = _load_sent_data(data_dir)
    return key in data


def get_sent_info(recruiter: dict, data_dir: Path) -> dict | None:
    key = get_recipient_key(recruiter)
    if not key:
        return None
    return _load_sent_data(data_dir).get(key)


def mark_as_sent(recruiter: dict, data_dir: Path) -> None:
    key = get_recipient_key(recruiter)
    if not key:
        return

    data = _load_sent_data(data_dir)
    data[key] = {
        "email": normalize_email(recruiter.get("email", "")),
        "linkedin_url": normalize_linkedin_url(recruiter.get("linkedin_url", "")),
        "name": recruiter.get("name", ""),
        "company": recruiter.get("company", ""),
        "sent_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    _save_sent_data(data_dir, data)


def load_all_sent_keys(data_dir: Path) -> set[str]:
    return set(_load_sent_data(data_dir).keys())


def get_sent_count(data_dir: Path) -> int:
    return len(_load_sent_data(data_dir))