import threading
import uuid
from pathlib import Path
from werkzeug.utils import secure_filename

from flask import Flask, jsonify, render_template, request, send_file

from config import (
    DATA_DIR,
    DEFAULT_MAX_RESULTS,
    EMAIL_DELAY_SECONDS,
    GMAIL_APP_PASSWORD,
    LINKEDIN_PROFILE,
    MASTER_RECRUITERS_FILE,
    OUTPUT_DIR,
    RESUME_DIR,
    RESUME_PATH,
    ROLE,
    SENDER_EMAIL,
    SENDER_NAME,
    SENDER_PHONE,
    SESSION_FILE,
    TIME_FILTERS,
    get_configured_resume,
)
from linkedin.exporter import export_recruiters_to_excel
from linkedin.master_tracker import append_to_master, mark_email_sent_in_master, sync_latest_export_to_master
from linkedin.sent_tracker import get_sent_info, is_already_sent, mark_as_sent
from linkedin.mailer import (
    DEFAULT_BODY,
    DEFAULT_SUBJECT,
    get_default_body,
    get_default_subject,
    send_recruiter_email,
)
from linkedin.job_store import load_all_jobs, persist_job
from linkedin.scraper import LinkedInScraper

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024

jobs: dict[str, dict] = load_all_jobs(DATA_DIR)


def _save_job(job_id: str) -> None:
    persist_job(DATA_DIR, jobs, job_id)
resume_path: Path | None = None

ALLOWED_RESUME_EXTENSIONS = {".pdf", ".doc", ".docx"}


def get_active_resume() -> Path | None:
    configured = get_configured_resume()
    if configured:
        return configured
    if RESUME_PATH:
        return None
    resumes = sorted(
        (f for f in RESUME_DIR.iterdir() if f.suffix.lower() in ALLOWED_RESUME_EXTENSIONS),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return resumes[0] if resumes else None


def init_resume_path() -> None:
    global resume_path
    resume_path = get_active_resume()


init_resume_path()


def _resolve_time_filter(time_period: str) -> tuple[str, str]:
    period = time_period or "24h"
    info = TIME_FILTERS.get(period, TIME_FILTERS["24h"])
    return period, info["code"]


def _build_email_params(data: dict) -> tuple[dict, str | None]:
    sender_email = data.get("sender_email", "").strip() or SENDER_EMAIL
    sender_password = data.get("sender_password", "").strip() or GMAIL_APP_PASSWORD
    my_name = data.get("my_name", "").strip() or SENDER_NAME

    if not sender_email or not sender_password or not my_name:
        return {}, "Missing sender details in .env (SENDER_EMAIL, GOOGLE_PASSWORD, SENDER_NAME)"

    active_resume = get_active_resume()
    if not active_resume or not active_resume.exists():
        if RESUME_PATH:
            return {}, f"Resume not found at RESUME_PATH in .env: {RESUME_PATH}"
        return {}, "Set RESUME_PATH in .env"

    custom_body = data.get("body_template", "").strip()
    custom_subject = data.get("subject_template", "").strip()
    use_prompt = (
        not custom_body
        or "[RECRUITER_NAME]" in custom_body
        or "[COMPANY_NAME]" in custom_body
    )

    return {
        "sender_email": sender_email,
        "sender_password": sender_password,
        "my_name": my_name,
        "job_title": data.get("job_title", "").strip() or ROLE,
        "role": data.get("role", "").strip() or ROLE,
        "my_phone": data.get("my_phone", "").strip() or SENDER_PHONE,
        "my_linkedin": data.get("my_linkedin", "").strip() or LINKEDIN_PROFILE,
        "subject_template": custom_subject,
        "body_template": custom_body,
        "use_cold_email_prompt": use_prompt,
        "resume_path": active_resume,
    }, None


def _auto_send_emails(job_id: str, recruiters: list[dict], params: dict) -> dict:
    import time

    email_params, err = _build_email_params(params)
    if err:
        jobs[job_id]["email_summary"] = {"error": err}
        _save_job(job_id)
        return {"sent": 0, "failed": 0, "skipped": len(recruiters), "error": err}

    active_resume = email_params.pop("resume_path")
    targets = [r for r in recruiters if r.get("email")]
    sent_count = 0
    failed_count = 0

    if "sent_emails" not in jobs[job_id]:
        jobs[job_id]["sent_emails"] = {}

    for recruiter in targets:
        email_key = recruiter["email"].lower()
        if is_already_sent(recruiter, DATA_DIR):
            jobs[job_id]["sent_emails"][email_key] = "already_sent"
    _save_job(job_id)

    to_send = [r for r in targets if not is_already_sent(r, DATA_DIR)]
    already_sent_count = len(targets) - len(to_send)

    for idx, recruiter in enumerate(to_send):
        email_key = recruiter["email"].lower()
        label = recruiter.get("name") or recruiter.get("email")
        jobs[job_id]["phase"] = "email"
        jobs[job_id]["message"] = f"Sending email {idx + 1}/{len(to_send)} to {label}"
        jobs[job_id]["progress"] = {
            "current": idx + 1,
            "total": len(to_send),
            "phase": "email",
        }

        result = send_recruiter_email(
            recruiter=recruiter,
            resume_path=active_resume,
            **email_params,
        )
        if result["success"]:
            sent_count += 1
            jobs[job_id]["sent_emails"][email_key] = "sent"
            mark_as_sent(recruiter, DATA_DIR)
            sent_info = get_sent_info(recruiter, DATA_DIR)
            if sent_info:
                mark_email_sent_in_master(
                    recruiter,
                    MASTER_RECRUITERS_FILE,
                    sent_info.get("sent_at", ""),
                )
        else:
            failed_count += 1
            jobs[job_id]["sent_emails"][email_key] = "failed"

        _save_job(job_id)
        if idx < len(to_send) - 1:
            time.sleep(EMAIL_DELAY_SECONDS)

    summary = {
        "sent": sent_count,
        "failed": failed_count,
        "already_sent": already_sent_count,
        "skipped": len(recruiters) - len(targets),
    }
    jobs[job_id]["email_summary"] = summary
    _save_job(job_id)
    return summary


def run_search_job(job_id: str, params: dict) -> None:
    jobs[job_id]["status"] = "running"
    jobs[job_id]["phase"] = "search"
    jobs[job_id]["message"] = "Starting automated pipeline..."
    _save_job(job_id)

    try:
        time_period, time_code = _resolve_time_filter(params.get("time_period", "24h"))
        period_label = TIME_FILTERS.get(time_period, {}).get("label", time_period)

        with LinkedInScraper(headless=True) as scraper:
            if not scraper.is_logged_in():
                email = params.get("linkedin_email", "")
                password = params.get("linkedin_password", "")
                if email and password:
                    jobs[job_id]["message"] = "Logging into LinkedIn..."
                    _save_job(job_id)
                    result = scraper.login(email, password)
                    if not result["success"]:
                        jobs[job_id]["status"] = "error"
                        jobs[job_id]["message"] = result["message"]
                        _save_job(job_id)
                        return
                else:
                    jobs[job_id]["status"] = "error"
                    jobs[job_id]["message"] = (
                        "Not logged in. Run 'python login_manual.py' in a new terminal."
                    )
                    _save_job(job_id)
                    return

            def on_progress(msg, current, total):
                jobs[job_id]["message"] = f"[{period_label}] {msg}"
                jobs[job_id]["progress"] = {
                    "current": current,
                    "total": total,
                    "phase": "search",
                }
                _save_job(job_id)

            recruiters = scraper.search_recruiters(
                job_title=params.get("job_title", ""),
                industry=params.get("industry", ""),
                location=params.get("location", ""),
                max_results=int(params.get("max_results", DEFAULT_MAX_RESULTS)),
                time_period=time_period,
                time_filter_code=time_code,
                progress_callback=on_progress,
            )

            jobs[job_id]["phase"] = "export"
            jobs[job_id]["message"] = "Generating Excel file..."
            _save_job(job_id)
            filepath = export_recruiters_to_excel(recruiters, OUTPUT_DIR)

            jobs[job_id]["message"] = "Updating Master_Recruiters.xlsx..."
            _save_job(job_id)
            master_stats = append_to_master(
                recruiters,
                MASTER_RECRUITERS_FILE,
                source="LinkedIn Search",
            )
            jobs[job_id]["master_stats"] = master_stats
            jobs[job_id]["master_file"] = str(MASTER_RECRUITERS_FILE)

            jobs[job_id]["recruiters"] = recruiters
            jobs[job_id]["result_count"] = len(recruiters)
            jobs[job_id]["file"] = str(filepath)
            jobs[job_id]["time_period"] = time_period
            _save_job(job_id)

            if params.get("auto_send_emails", True):
                summary = _auto_send_emails(job_id, recruiters, params)
                jobs[job_id]["status"] = "completed"
                jobs[job_id]["phase"] = "done"
                jobs[job_id]["message"] = (
                    f"Done! Found {len(recruiters)} recruiters. "
                    f"Master: +{master_stats.get('added', 0)} new, "
                    f"{master_stats.get('total_in_master', 0)} total. "
                    f"Emails sent: {summary.get('sent', 0)}, "
                    f"already sent (skipped): {summary.get('already_sent', 0)}, "
                    f"failed: {summary.get('failed', 0)}, "
                    f"no email: {summary.get('skipped', 0)}."
                )
                if summary.get("error"):
                    jobs[job_id]["message"] = (
                        f"Search done ({len(recruiters)} recruiters). Email error: {summary['error']}"
                    )
                _save_job(job_id)
            else:
                jobs[job_id]["status"] = "completed"
                jobs[job_id]["phase"] = "done"
                jobs[job_id]["message"] = (
                    f"Found {len(recruiters)} recruiters. "
                    f"Master: +{master_stats.get('added', 0)} new, "
                    f"{master_stats.get('total_in_master', 0)} total."
                )
                _save_job(job_id)

    except Exception as e:
        jobs[job_id]["status"] = "error"
        jobs[job_id]["message"] = str(e)
        _save_job(job_id)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/favicon.ico")
def favicon():
    return "", 204


@app.route("/api/session-status", methods=["GET"])
def session_status():
    has_file = SESSION_FILE.exists()
    try:
        with LinkedInScraper(headless=True) as scraper:
            if scraper.is_logged_in():
                return jsonify({
                    "logged_in": True,
                    "has_session_file": has_file,
                    "message": "LinkedIn session is active. You can start searching.",
                })
            return jsonify({
                "logged_in": False,
                "has_session_file": has_file,
                "message": (
                    "No active session. Run 'python login_manual.py' in a new terminal."
                ),
            })
    except Exception as e:
        return jsonify({
            "logged_in": False,
            "has_session_file": has_file,
            "message": str(e),
        }), 500


@app.route("/api/login-check", methods=["POST"])
def login_check():
    data = request.get_json() or {}
    try:
        with LinkedInScraper(headless=True) as scraper:
            if scraper.is_logged_in():
                return jsonify({
                    "logged_in": True,
                    "message": "Session active — ready to search!",
                })

            email = data.get("linkedin_email", "")
            password = data.get("linkedin_password", "")
            if not email or not password:
                return jsonify({
                    "logged_in": False,
                    "message": (
                        "No saved session. Open a new terminal and run: "
                        "python login_manual.py"
                    ),
                })

            result = scraper.login(email, password)
            return jsonify({
                "logged_in": result["success"],
                "message": result["message"],
            })
    except Exception as e:
        return jsonify({"logged_in": False, "message": str(e)}), 500


@app.route("/api/search", methods=["POST"])
def start_search():
    data = request.get_json() or {}
    job_id = str(uuid.uuid4())

    jobs[job_id] = {
        "status": "queued",
        "message": "Queued",
        "progress": {"current": 0, "total": 0},
        "file": None,
        "result_count": 0,
        "sent_emails": {},
    }
    _save_job(job_id)

    thread = threading.Thread(target=run_search_job, args=(job_id, data), daemon=True)
    thread.start()

    return jsonify({"job_id": job_id})


@app.route("/api/status/<job_id>")
def job_status(job_id: str):
    job = jobs.get(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404

    response = {
        "status": job["status"],
        "message": job["message"],
        "phase": job.get("phase", ""),
        "progress": job.get("progress", {}),
        "result_count": job.get("result_count", 0),
        "has_file": bool(job.get("file")),
        "email_summary": job.get("email_summary", {}),
        "time_period": job.get("time_period", ""),
        "master_stats": job.get("master_stats", {}),
        "has_master_file": bool(job.get("master_file")) and Path(job.get("master_file", "")).exists(),
    }
    return jsonify(response)


@app.route("/api/master/sync", methods=["POST"])
def sync_master():
    stats = sync_latest_export_to_master(OUTPUT_DIR, MASTER_RECRUITERS_FILE)
    if stats.get("error"):
        return jsonify(stats), 404
    return jsonify(stats)


@app.route("/api/master/status", methods=["GET"])
def master_status():
    exists = MASTER_RECRUITERS_FILE.exists()
    latest = None
    from linkedin.master_tracker import get_latest_export
    latest_file = get_latest_export(OUTPUT_DIR)
    if latest_file:
        latest = latest_file.name
    return jsonify({
        "master_exists": exists,
        "master_file": str(MASTER_RECRUITERS_FILE),
        "latest_daily_export": latest,
    })


@app.route("/api/master/download")
def download_master():
    if not MASTER_RECRUITERS_FILE.exists():
        stats = sync_latest_export_to_master(OUTPUT_DIR, MASTER_RECRUITERS_FILE)
        if stats.get("error") or not MASTER_RECRUITERS_FILE.exists():
            return jsonify({"error": "Master file not found. Run a search first."}), 404

    return send_file(
        MASTER_RECRUITERS_FILE,
        as_attachment=True,
        download_name=MASTER_RECRUITERS_FILE.name,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.route("/api/download/<job_id>")
def download_file(job_id: str):
    job = jobs.get(job_id)
    if not job or job["status"] != "completed" or not job.get("file"):
        return jsonify({"error": "File not ready"}), 404

    filepath = Path(job["file"])
    if not filepath.exists():
        return jsonify({"error": "File not found"}), 404

    return send_file(
        filepath,
        as_attachment=True,
        download_name=filepath.name,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.route("/api/preview/<job_id>")
def preview_results(job_id: str):
    job = jobs.get(job_id)
    if not job or job["status"] != "completed":
        return jsonify({"error": "Results not ready"}), 404

    sent_emails = dict(job.get("sent_emails", {}))
    for recruiter in job.get("recruiters", []):
        if recruiter.get("email") and is_already_sent(recruiter, DATA_DIR):
            sent_emails[recruiter["email"].lower()] = "already_sent"

    return jsonify({
        "recruiters": job.get("recruiters", []),
        "sent_emails": sent_emails,
    })


@app.route("/api/time-filters", methods=["GET"])
def time_filters():
    return jsonify({
        "filters": [
            {"id": key, "label": val["label"]}
            for key, val in TIME_FILTERS.items()
        ],
        "default": "24h",
    })


@app.route("/api/send-email-one", methods=["POST"])
def send_email_one():
    data = request.get_json() or {}
    search_job_id = data.get("search_job_id")
    recruiter_index = data.get("recruiter_index")

    if not search_job_id or search_job_id not in jobs:
        return jsonify({"error": "Invalid search job. Run a search first."}), 400

    job = jobs[search_job_id]
    if job["status"] != "completed":
        return jsonify({"error": "Search not completed yet."}), 400

    recruiters = job.get("recruiters", [])
    if recruiter_index is None or recruiter_index < 0 or recruiter_index >= len(recruiters):
        return jsonify({"error": "Invalid recruiter index."}), 400

    recruiter = recruiters[recruiter_index]
    if not recruiter.get("email"):
        return jsonify({"error": "This recruiter has no email address."}), 400

    if is_already_sent(recruiter, DATA_DIR) and not data.get("force_resend"):
        info = get_sent_info(recruiter, DATA_DIR) or {}
        return jsonify({
            "success": False,
            "already_sent": True,
            "message": f"Email already sent on {info.get('sent_at', 'unknown date')}",
            "sent_at": info.get("sent_at", ""),
        }), 409

    params, err = _build_email_params(data)
    if err:
        return jsonify({"error": err}), 400

    active_resume = params.pop("resume_path")
    result = send_recruiter_email(
        recruiter=recruiter,
        resume_path=active_resume,
        **params,
    )

    email_key = recruiter["email"].lower()
    if "sent_emails" not in job:
        job["sent_emails"] = {}

    if result["success"]:
        job["sent_emails"][email_key] = "sent"
        mark_as_sent(recruiter, DATA_DIR)
        sent_info = get_sent_info(recruiter, DATA_DIR)
        if sent_info:
            mark_email_sent_in_master(
                recruiter,
                MASTER_RECRUITERS_FILE,
                sent_info.get("sent_at", ""),
            )
        _save_job(search_job_id)
        return jsonify(result)
    else:
        job["sent_emails"][email_key] = "failed"
        _save_job(search_job_id)
        return jsonify(result), 500


@app.route("/api/upload-resume", methods=["POST"])
def upload_resume():
    global resume_path

    if "resume" not in request.files:
        return jsonify({"error": "No resume file uploaded"}), 400

    file = request.files["resume"]
    if not file or not file.filename:
        return jsonify({"error": "No file selected"}), 400

    filename = secure_filename(file.filename)
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_RESUME_EXTENSIONS:
        return jsonify({"error": "Resume must be PDF, DOC, or DOCX"}), 400

    for old in RESUME_DIR.glob("*"):
        old.unlink()

    resume_path = RESUME_DIR / filename
    file.save(resume_path)

    return jsonify({
        "success": True,
        "filename": filename,
        "message": f"Resume uploaded: {filename}",
    })


@app.route("/api/resume-status", methods=["GET"])
def resume_status():
    active = get_active_resume()
    if active and active.exists():
        return jsonify({
            "uploaded": True,
            "filename": active.name,
            "path": str(active),
            "source": "env" if get_configured_resume() else "upload",
        })
    return jsonify({
        "uploaded": False,
        "path": RESUME_PATH or "",
        "message": "Set RESUME_PATH in .env to your resume PDF",
    })


@app.route("/api/env-config", methods=["GET"])
def env_config():
    active = get_active_resume()
    return jsonify({
        "sender_email": SENDER_EMAIL,
        "sender_name": SENDER_NAME,
        "sender_phone": SENDER_PHONE,
        "role": ROLE,
        "linkedin_profile": LINKEDIN_PROFILE,
        "resume_path": RESUME_PATH,
        "resume_ready": bool(active),
        "resume_filename": active.name if active else "",
        "has_env_password": bool(GMAIL_APP_PASSWORD),
        "env_loaded": bool(SENDER_EMAIL and SENDER_NAME and GMAIL_APP_PASSWORD),
    })


@app.route("/api/email-defaults", methods=["GET"])
def email_defaults():
    active = get_active_resume()
    return jsonify({
        "subject_template": get_default_subject(),
        "body_template": get_default_body(),
        "sender_email": SENDER_EMAIL,
        "my_name": SENDER_NAME,
        "sender_phone": SENDER_PHONE,
        "role": ROLE,
        "linkedin_profile": LINKEDIN_PROFILE,
        "job_title": ROLE,
        "resume_path": RESUME_PATH,
        "resume_ready": bool(active),
        "resume_filename": active.name if active else "",
        "has_env_password": bool(GMAIL_APP_PASSWORD),
        "env_loaded": bool(SENDER_EMAIL and SENDER_NAME and GMAIL_APP_PASSWORD),
    })


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="LinkedIn Recruiter Email Finder")
    parser.add_argument("--port", type=int, default=5000, help="Port to run on (default: 5000)")
    parser.add_argument("--host", default="0.0.0.0", help="Host to bind to (default: 0.0.0.0)")
    args = parser.parse_args()

    print(f"Open http://localhost:{args.port} in your browser")
    app.run(debug=True, use_reloader=False, host=args.host, port=args.port)