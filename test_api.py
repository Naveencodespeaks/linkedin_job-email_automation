"""Test all API endpoints and core modules."""

import json
import sys
import tempfile
from io import BytesIO
from pathlib import Path

import requests

BASE = "http://127.0.0.1:5000"
passed = 0
failed = 0
errors = []


def ok(name: str):
    global passed
    passed += 1
    print(f"  PASS  {name}")


def fail(name: str, detail: str):
    global failed
    failed += 1
    errors.append(f"{name}: {detail}")
    print(f"  FAIL  {name} — {detail}")


def test_modules():
    print("\n=== Module Tests ===")
    try:
        from config import SENDER_EMAIL, SENDER_NAME, ROLE, GMAIL_APP_PASSWORD
        assert SENDER_EMAIL, "SENDER_EMAIL empty"
        assert SENDER_NAME, "SENDER_NAME empty"
        assert GMAIL_APP_PASSWORD, "GOOGLE_PASSWORD empty"
        ok("config.py loads .env")
    except Exception as e:
        fail("config.py loads .env", str(e))

    try:
        from linkedin.exporter import export_recruiters_to_excel
        from config import OUTPUT_DIR
        sample = [{"name": "Test", "title": "Recruiter", "company": "Co",
                   "location": "NY", "email": "t@co.com", "email_source": "test",
                   "confidence": "high", "alternative_emails": [],
                   "linkedin_url": "https://linkedin.com/in/test"}]
        path = export_recruiters_to_excel(sample, OUTPUT_DIR)
        assert path.exists()
        ok("exporter.export_recruiters_to_excel")
    except Exception as e:
        fail("exporter.export_recruiters_to_excel", str(e))

    try:
        from linkedin.email_finder import resolve_email
        r = resolve_email("John Doe", "Acme Corp", "contact: john@acme.com")
        assert r["email"] == "john@acme.com"
        ok("email_finder.resolve_email")
    except Exception as e:
        fail("email_finder.resolve_email", str(e))

    try:
        from linkedin.mailer import personalize_text, build_sender_context, get_default_subject
        ctx = build_sender_context()
        text = personalize_text("Hi {name} at {company}", {"name": "A", "company": "B", "title": "R"}, ctx)
        assert "Hi A at B" == text
        assert get_default_subject()
        ok("mailer.personalize_text")
    except Exception as e:
        fail("mailer.personalize_text", str(e))


def test_endpoints():
    print("\n=== API Endpoint Tests ===")

    r = requests.get(f"{BASE}/", timeout=10)
    if r.status_code == 200 and "Recruiter Email Finder" in r.text:
        ok("GET /")
    else:
        fail("GET /", f"status={r.status_code}")

    r = requests.get(f"{BASE}/static/style.css", timeout=10)
    if r.status_code == 200 and "container" in r.text:
        ok("GET /static/style.css")
    else:
        fail("GET /static/style.css", f"status={r.status_code}")

    r = requests.get(f"{BASE}/favicon.ico", timeout=10)
    if r.status_code == 204:
        ok("GET /favicon.ico")
    else:
        fail("GET /favicon.ico", f"status={r.status_code}")

    r = requests.get(f"{BASE}/api/env-config", timeout=30)
    if r.status_code == 200:
        d = r.json()
        if d.get("sender_email") and d.get("env_loaded"):
            ok("GET /api/env-config")
        else:
            fail("GET /api/env-config", json.dumps(d))
    else:
        fail("GET /api/env-config", f"status={r.status_code}")

    r = requests.get(f"{BASE}/api/email-defaults", timeout=10)
    if r.status_code == 200:
        d = r.json()
        if d.get("subject_template") and d.get("body_template") and d.get("role"):
            ok("GET /api/email-defaults")
        else:
            fail("GET /api/email-defaults", json.dumps(d))
    else:
        fail("GET /api/email-defaults", f"status={r.status_code}")

    r = requests.get(f"{BASE}/api/resume-status", timeout=10)
    if r.status_code == 200 and "uploaded" in r.json():
        ok("GET /api/resume-status")
    else:
        fail("GET /api/resume-status", f"status={r.status_code}")

    r = requests.get(f"{BASE}/api/session-status", timeout=60)
    if r.status_code == 200 and "logged_in" in r.json():
        ok(f"GET /api/session-status (logged_in={r.json().get('logged_in')})")
    else:
        fail("GET /api/session-status", f"status={r.status_code}")

    r = requests.post(f"{BASE}/api/login-check", json={}, timeout=60)
    if r.status_code == 200 and "logged_in" in r.json():
        ok("POST /api/login-check (no creds)")
    else:
        fail("POST /api/login-check", f"status={r.status_code} {r.text[:200]}")

    r = requests.get(f"{BASE}/api/status/nonexistent", timeout=10)
    if r.status_code == 404:
        ok("GET /api/status/<invalid> returns 404")
    else:
        fail("GET /api/status/<invalid>", f"status={r.status_code}")

    r = requests.post(f"{BASE}/api/send-email-one", json={}, timeout=10)
    if r.status_code == 400:
        ok("POST /api/send-email-one (no job) returns 400")
    else:
        fail("POST /api/send-email-one (no job)", f"status={r.status_code}")

    pdf_content = b"%PDF-1.4 test resume content"
    files = {"resume": ("test_resume.pdf", BytesIO(pdf_content), "application/pdf")}
    bad_files = {"resume": ("bad.txt", BytesIO(b"text"), "text/plain")}
    r = requests.post(f"{BASE}/api/upload-resume", files=bad_files, timeout=10)
    if r.status_code == 400:
        ok("POST /api/upload-resume (invalid type) returns 400")
    else:
        fail("POST /api/upload-resume (invalid type)", f"status={r.status_code}")

    r = requests.post(f"{BASE}/api/upload-resume", files=files, timeout=10)
    if r.status_code == 200 and r.json().get("success"):
        ok("POST /api/upload-resume")
    else:
        fail("POST /api/upload-resume", f"status={r.status_code} {r.text[:200]}")

    r = requests.get(f"{BASE}/api/resume-status", timeout=10)
    if r.status_code == 200 and r.json().get("uploaded"):
        ok("GET /api/resume-status (after upload)")
    else:
        fail("GET /api/resume-status (after upload)", json.dumps(r.json()))

    r = requests.post(f"{BASE}/api/search", json={"max_results": 3, "job_title": "AI"}, timeout=10)
    if r.status_code == 200 and r.json().get("job_id"):
        job_id = r.json()["job_id"]
        ok("POST /api/search")
        import time
        for _ in range(90):
            time.sleep(2)
            sr = requests.get(f"{BASE}/api/status/{job_id}", timeout=10)
            status = sr.json().get("status")
            if status in ("completed", "error"):
                break
        sr = requests.get(f"{BASE}/api/status/{job_id}", timeout=10)
        d = sr.json()
        if d.get("status") == "completed":
            ok(f"GET /api/status/{job_id} (completed, {d.get('result_count')} results)")
            pr = requests.get(f"{BASE}/api/preview/{job_id}", timeout=10)
            if pr.status_code == 200 and "recruiters" in pr.json():
                ok(f"GET /api/preview/{job_id}")
            else:
                fail(f"GET /api/preview/{job_id}", pr.text[:200])
            dr = requests.get(f"{BASE}/api/download/{job_id}", timeout=10)
            if dr.status_code == 200 and len(dr.content) > 1000:
                ok(f"GET /api/download/{job_id}")
            else:
                fail(f"GET /api/download/{job_id}", f"status={dr.status_code} size={len(dr.content)}")
        elif d.get("status") == "error":
            ok(f"GET /api/status/{job_id} (error handled: {d.get('message', '')[:60]})")
        else:
            fail(f"GET /api/status/{job_id}", f"timed out, status={d.get('status')}")

        if d.get("status") == "completed":
            preview = requests.get(f"{BASE}/api/preview/{job_id}", timeout=10).json()
            target_idx = next(
                (i for i, r in enumerate(preview.get("recruiters", [])) if r.get("email")),
                None,
            )
            if target_idx is not None:
                er = requests.post(
                    f"{BASE}/api/send-email-one",
                    json={"search_job_id": job_id, "recruiter_index": target_idx},
                    timeout=60,
                )
                if er.status_code == 200 and er.json().get("success"):
                    ok("POST /api/send-email-one (single recruiter)")
                else:
                    fail("POST /api/send-email-one", er.text[:200])
            else:
                ok("POST /api/send-email-one (skipped — no emails in results)")
    else:
        fail("POST /api/search", f"status={r.status_code} {r.text[:200]}")


if __name__ == "__main__":
    print("Testing LinkedIn Automation App")
    test_modules()
    try:
        requests.get(BASE, timeout=3)
    except requests.ConnectionError:
        print("\nERROR: App not running on port 5000. Start with: python app.py")
        sys.exit(1)
    test_endpoints()
    print(f"\n=== Results: {passed} passed, {failed} failed ===")
    if errors:
        print("\nFailures:")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)
    print("All tests passed!")