import re
import smtplib
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Callable, Optional

from config import (
    CURRENT_ROLE,
    EMAIL_DELAY_SECONDS,
    GMAIL_SMTP_HOST,
    GMAIL_SMTP_PORT,
    LINKEDIN_PROFILE,
    LOCATION,
    ROLE,
    SENDER_EMAIL,
    SENDER_NAME,
    SENDER_PHONE,
)

DEFAULT_SUBJECT = "Interest in Agentic AI & Generative AI Opportunities — {my_name}"
DEFAULT_BODY = ""


def _recruiter_name(recruiter: dict) -> str:
    name = (recruiter.get("name") or "").strip()
    return name if name else "Hiring Manager"


def _company_name(recruiter: dict) -> str:
    company = (recruiter.get("company") or "").strip()
    return company if company else "your organization"


def generate_cold_email(recruiter: dict, context: dict | None = None) -> tuple[str, str]:
    """Professional cold email per job-application prompt (under 180 words)."""
    ctx = context or build_sender_context()
    recruiter_name = _recruiter_name(recruiter)
    company_name = _company_name(recruiter)
    my_name = ctx.get("my_name") or SENDER_NAME or "Sai Naveen"
    current_role = ctx.get("current_role") or CURRENT_ROLE
    location = ctx.get("location") or LOCATION
    phone = ctx.get("my_phone") or SENDER_PHONE
    email = ctx.get("my_email") or SENDER_EMAIL
    linkedin = ctx.get("my_linkedin") or LINKEDIN_PROFILE

    subject = (
        f"Application for Agentic AI & Python Roles — {my_name} | Interest in {company_name}"
    )

    body = f"""Dear {recruiter_name},

I hope you are doing well. I am writing to express my interest in opportunities at {company_name} related to Agentic AI, Generative AI, Python Development, and Business Automation.

I am {my_name}, currently serving as {current_role}, based in {location}. My key experience includes:

• Developing AI-powered applications using Python
• Building Generative AI and Agentic AI solutions with LLMs and AI agents
• Workflow automation and business process automation
• API integrations and backend development
• Prompt engineering and AI solution design

I would welcome the opportunity to contribute to your team at {company_name}. I have attached my resume for your review and would appreciate any suitable roles you may be hiring for.

Thank you for your time and consideration.

Best regards,
{my_name}
{phone}
{email}
{linkedin}
"""
    return subject, body


def get_default_subject() -> str:
    return DEFAULT_SUBJECT.replace("{my_name}", SENDER_NAME or "Sai Naveen")


def get_default_body() -> str:
    sample_recruiter = {"name": "[RECRUITER_NAME]", "company": "[COMPANY_NAME]"}
    _, body = generate_cold_email(sample_recruiter)
    return body


def build_sender_context(
    sender_email: str = "",
    my_name: str = "",
    job_title: str = "",
    role: str = "",
    my_phone: str = "",
    my_linkedin: str = "",
    current_role: str = "",
    location: str = "",
) -> dict:
    return {
        "my_name": my_name or SENDER_NAME,
        "my_email": sender_email or SENDER_EMAIL,
        "job_title": job_title or ROLE or "Agentic AI & Python Development",
        "role": role or ROLE or "Agentic AI, Generative AI, and Python Development",
        "my_phone": my_phone or SENDER_PHONE,
        "my_linkedin": my_linkedin or LINKEDIN_PROFILE,
        "current_role": current_role or CURRENT_ROLE,
        "location": location or LOCATION,
    }


def _first_name(full_name: str) -> str:
    parts = re.sub(r"[^\w\s]", "", full_name or "").strip().split()
    return parts[0] if parts else "Hiring Manager"


def personalize_text(template: str, recruiter: dict, context: dict) -> str:
    name = _recruiter_name(recruiter)
    replacements = {
        "{name}": name,
        "[RECRUITER_NAME]": name,
        "{first_name}": _first_name(name),
        "{company}": _company_name(recruiter),
        "[COMPANY_NAME]": _company_name(recruiter),
        "{title}": recruiter.get("title") or "Recruiter",
        "{job_title}": context.get("job_title") or ROLE or "relevant",
        "{role}": context.get("role") or ROLE or "AI and software development",
        "{my_name}": context.get("my_name") or SENDER_NAME,
        "{my_email}": context.get("my_email") or SENDER_EMAIL,
        "{my_phone}": context.get("my_phone") or SENDER_PHONE,
        "{my_linkedin}": context.get("my_linkedin") or LINKEDIN_PROFILE,
        "{current_role}": context.get("current_role") or CURRENT_ROLE,
        "{location}": context.get("location") or LOCATION,
    }
    result = template
    for key, value in replacements.items():
        result = result.replace(key, value)
    return result


def _attach_resume(message: MIMEMultipart, resume_path: Path) -> None:
    with open(resume_path, "rb") as f:
        part = MIMEBase("application", "octet-stream")
        part.set_payload(f.read())
    encoders.encode_base64(part)
    part.add_header("Content-Disposition", f'attachment; filename="{resume_path.name}"')
    message.attach(part)


def send_single_email(
    sender_email: str,
    sender_password: str,
    recipient_email: str,
    subject: str,
    body: str,
    resume_path: Path,
) -> None:
    password = sender_password.replace(" ", "")
    message = MIMEMultipart()
    message["From"] = sender_email
    message["To"] = recipient_email
    message["Subject"] = subject
    message.attach(MIMEText(body, "plain"))
    _attach_resume(message, resume_path)

    with smtplib.SMTP(GMAIL_SMTP_HOST, GMAIL_SMTP_PORT, timeout=30) as server:
        server.starttls()
        server.login(sender_email, password)
        server.sendmail(sender_email, recipient_email, message.as_string())


def send_recruiter_email(
    recruiter: dict,
    sender_email: str,
    sender_password: str,
    resume_path: Path,
    my_name: str = "",
    job_title: str = "",
    role: str = "",
    my_phone: str = "",
    my_linkedin: str = "",
    current_role: str = "",
    location: str = "",
    subject_template: str = "",
    body_template: str = "",
    use_cold_email_prompt: bool = True,
) -> dict:
    if not recruiter.get("email"):
        return {"success": False, "error": "No email address for this recruiter"}

    context = build_sender_context(
        sender_email=sender_email,
        my_name=my_name,
        job_title=job_title,
        role=role,
        my_phone=my_phone,
        my_linkedin=my_linkedin,
        current_role=current_role,
        location=location,
    )

    recipient = recruiter["email"]

    if use_cold_email_prompt and not body_template:
        subject, body = generate_cold_email(recruiter, context)
    else:
        subject = personalize_text(
            subject_template or DEFAULT_SUBJECT, recruiter, context
        )
        body = personalize_text(
            body_template or get_default_body(), recruiter, context
        )

    try:
        send_single_email(
            sender_email=sender_email,
            sender_password=sender_password,
            recipient_email=recipient,
            subject=subject,
            body=body,
            resume_path=resume_path,
        )
        return {
            "success": True,
            "email": recipient,
            "name": recruiter.get("name", ""),
            "message": f"Email sent to {recipient}",
            "subject": subject,
        }
    except Exception as e:
        return {
            "success": False,
            "email": recipient,
            "name": recruiter.get("name", ""),
            "error": str(e),
        }