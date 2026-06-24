import json
import threading
from pathlib import Path

JOBS_DIR_NAME = "jobs"


def _jobs_dir(data_dir: Path) -> Path:
    path = data_dir / JOBS_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def _job_path(data_dir: Path, job_id: str) -> Path:
    return _jobs_dir(data_dir) / f"{job_id}.json"


def load_all_jobs(data_dir: Path) -> dict[str, dict]:
    jobs: dict[str, dict] = {}
    for path in _jobs_dir(data_dir).glob("*.json"):
        try:
            with open(path, "r") as f:
                jobs[path.stem] = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue
    recover_stale_jobs(jobs, data_dir)
    return jobs


def recover_stale_jobs(jobs: dict[str, dict], data_dir: Path) -> None:
    for job_id, job in jobs.items():
        if job.get("status") in ("running", "queued"):
            job["status"] = "error"
            job["message"] = (
                "Job interrupted by server restart. Please run the search again."
            )
            save_job(data_dir, job_id, job)


def save_job(data_dir: Path, job_id: str, job: dict) -> None:
    path = _job_path(data_dir, job_id)
    with open(path, "w") as f:
        json.dump(job, f, indent=2, default=str)


_lock = threading.Lock()


def persist_job(data_dir: Path, jobs: dict[str, dict], job_id: str) -> None:
    job = jobs.get(job_id)
    if not job:
        return
    with _lock:
        save_job(data_dir, job_id, job)