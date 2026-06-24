import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "output"
MASTER_RECRUITERS_FILE = OUTPUT_DIR / "Master_Recruiters.xlsx"
COOKIES_FILE = DATA_DIR / "linkedin_cookies.json"
SESSION_FILE = DATA_DIR / "linkedin_session.json"

RESUME_DIR = DATA_DIR / "resume"
UPLOADS_DIR = DATA_DIR / "uploads"

DATA_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)
RESUME_DIR.mkdir(exist_ok=True)
UPLOADS_DIR.mkdir(exist_ok=True)

LINKEDIN_BASE_URL = "https://www.linkedin.com"
DEFAULT_MAX_RESULTS = 25
SEARCH_DELAY_MS = 2000
PROFILE_DELAY_MS = 3000

HUNTER_API_KEY = os.getenv("HUNTER_API_KEY", "")

GMAIL_SMTP_HOST = os.getenv("GMAIL_SMTP_HOST", "smtp.gmail.com")
GMAIL_SMTP_PORT = int(os.getenv("GMAIL_SMTP_PORT", "587"))
EMAIL_DELAY_SECONDS = int(os.getenv("EMAIL_DELAY_SECONDS", "8"))

TIME_FILTERS = {
    "1h": {"label": "Past 1 Hour", "code": "r3600"},
    "24h": {"label": "Past 24 Hours", "code": "r86400"},
    "1d": {"label": "Past 1 Day", "code": "r86400"},
    "1w": {"label": "Past 1 Week", "code": "r604800"},
    "1m": {"label": "Past 1 Month", "code": "r2592000"},
}
DEFAULT_TIME_PERIOD = os.getenv("DEFAULT_TIME_PERIOD", "24h")

SENDER_EMAIL = os.getenv("SENDER_EMAIL", "sainaveenadepu@gmail.com")
SENDER_NAME = os.getenv("SENDER_NAME", "Sai Naveen")
SENDER_PHONE = os.getenv("SENDER_PHONE_NUMBER", os.getenv("SENDER_PHONE", ""))
ROLE = os.getenv("ROLE", "")
LINKEDIN_PROFILE = os.getenv("LINKEDIN_LINK", os.getenv("LINKEDIN_PROFILE", ""))
GMAIL_APP_PASSWORD = os.getenv("GOOGLE_PASSWORD", os.getenv("GMAIL_APP_PASSWORD", ""))
CURRENT_ROLE = os.getenv("CURRENT_ROLE", "AI Generalist at Mahavir Group")
LOCATION = os.getenv("LOCATION", "Hyderabad, Telangana")
RESUME_PATH = os.getenv("RESUME_PATH", "")


def get_configured_resume() -> Path | None:
    if not RESUME_PATH:
        return None
    path = Path(RESUME_PATH)
    if not path.is_absolute():
        path = BASE_DIR / path
    return path if path.exists() else None