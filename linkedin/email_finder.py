import re
import requests
from typing import Optional

EMAIL_PATTERN = re.compile(
    r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"
)

COMMON_PATTERNS = [
    "{first}.{last}@{domain}",
    "{first}{last}@{domain}",
    "{f}{last}@{domain}",
    "{first}@{domain}",
    "{last}@{domain}",
]


def extract_emails_from_text(text: str) -> list[str]:
    if not text:
        return []
    found = EMAIL_PATTERN.findall(text)
    return list(dict.fromkeys(e.lower() for e in found))


def normalize_name(name: str) -> tuple[str, str]:
    parts = re.sub(r"[^\w\s]", "", name).strip().lower().split()
    if not parts:
        return "", ""
    first = parts[0]
    last = parts[-1] if len(parts) > 1 else ""
    return first, last


def guess_email_patterns(name: str, domain: str) -> list[str]:
    if not domain or not name:
        return []
    first, last = normalize_name(name)
    if not first:
        return []
    f = first[0] if first else ""
    guesses = []
    for pattern in COMMON_PATTERNS:
        try:
            email = pattern.format(first=first, last=last, f=f, domain=domain)
            if "@" in email and "." in email.split("@")[1]:
                guesses.append(email)
        except (KeyError, IndexError):
            continue
    return list(dict.fromkeys(guesses))


def find_domain_from_company(company: str) -> str:
    if not company:
        return ""
    slug = re.sub(r"[^\w\s]", "", company.lower())
    slug = re.sub(r"\s+(inc|llc|ltd|corp|corporation|company|co)\.?$", "", slug)
    slug = slug.strip().replace(" ", "")
    if slug:
        return f"{slug}.com"
    return ""


def verify_email_hunter(email: str, api_key: str) -> Optional[dict]:
    if not api_key or not email:
        return None
    try:
        resp = requests.get(
            "https://api.hunter.io/v2/email-verifier",
            params={"email": email, "api_key": api_key},
            timeout=10,
        )
        if resp.status_code == 200:
            return resp.json().get("data")
    except requests.RequestException:
        pass
    return None


def find_email_via_hunter(name: str, domain: str, api_key: str) -> Optional[str]:
    if not api_key or not name or not domain:
        return None
    first, last = normalize_name(name)
    try:
        resp = requests.get(
            "https://api.hunter.io/v2/email-finder",
            params={
                "domain": domain,
                "first_name": first,
                "last_name": last,
                "api_key": api_key,
            },
            timeout=10,
        )
        if resp.status_code == 200:
            data = resp.json().get("data", {})
            email = data.get("email")
            if email and data.get("score", 0) >= 50:
                return email.lower()
    except requests.RequestException:
        pass
    return None


def resolve_email(
    name: str,
    company: str,
    profile_text: str = "",
    hunter_api_key: str = "",
) -> dict:
    emails = extract_emails_from_text(profile_text)
    if emails:
        return {
            "email": emails[0],
            "source": "profile",
            "confidence": "high",
            "alternatives": emails[1:5],
        }

    domain = find_domain_from_company(company)
    if hunter_api_key and domain:
        found = find_email_via_hunter(name, domain, hunter_api_key)
        if found:
            return {
                "email": found,
                "source": "hunter.io",
                "confidence": "medium",
                "alternatives": [],
            }

    guesses = guess_email_patterns(name, domain)
    if guesses:
        return {
            "email": guesses[0],
            "source": "pattern_guess",
            "confidence": "low",
            "alternatives": guesses[1:4],
        }

    return {
        "email": "",
        "source": "not_found",
        "confidence": "none",
        "alternatives": [],
    }