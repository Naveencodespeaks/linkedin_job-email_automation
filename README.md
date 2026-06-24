# LinkedIn Recruiter Email Finder

A web-based automation tool that helps job seekers find hiring recruiters on LinkedIn, collect their contact emails, export the list to Excel, and send personalized outreach emails with a resume attached — one recruiter at a time.

---

## Problem It Solves

Job hunting is time-consuming. Finding the right recruiter, getting their email, writing a custom message, and attaching your resume for every opportunity can take hours.

**This project automates that workflow:**

| Manual process (pain) | What this tool does |
|----------------------|---------------------|
| Search LinkedIn for recruiters one by one | Searches recruiters hiring for your role automatically |
| Copy name, company, title into a spreadsheet | Scrapes profile data and finds emails |
| Build an Excel list manually | Exports a formatted `.xlsx` file for download |
| Write a separate email for each person | Generates personalized emails from templates |
| Attach resume and send via Gmail | Sends one email per recruiter with resume attached |

**Who is it for?** Job seekers, especially in tech/AI roles, who want to reach recruiters directly instead of only applying through job portals.

---

## How It Works (Flow)

```mermaid
flowchart TD
    A[Start App] --> B[Login to LinkedIn]
    B --> C{Session saved?}
    C -->|No| D[Run login_manual.py]
    C -->|Yes| E[Open Web UI]
    D --> E
    E --> F[Set search filters<br/>job title, industry, location]
    F --> G[Search LinkedIn for recruiters]
    G --> H[Visit each profile]
    H --> I[Extract email from contact info<br/>or pattern guess]
    I --> J[Show results in table]
    J --> K[Download Excel]
    J --> L[Upload resume]
    L --> M[Click Send on one recruiter]
    M --> N[Personalized email + resume via Gmail]
    N --> O{More recruiters?}
    O -->|Yes| M
    O -->|No| P[Done]
```

### Step-by-step

1. **LinkedIn login** — Log in once via `login_manual.py` (handles 2FA/CAPTCHA). Session is saved locally.
2. **Search** — App searches LinkedIn for people matching: `recruiter + hiring + talent acquisition + your role`.
3. **Scrape** — Visits each profile and collects name, title, company, location, LinkedIn URL, and email.
4. **Export** — Downloads an Excel file with all recruiter data.
5. **Email (one-by-one)** — Click **Send** on each row to email that single recruiter with your resume. No bulk send.

---

## Tech Stack

| Component | Technology |
|-----------|------------|
| Web UI | Flask + HTML/CSS/JavaScript |
| LinkedIn automation | Playwright (Chromium) |
| Excel export | openpyxl |
| Email sending | Gmail SMTP |
| Config | python-dotenv (`.env` file) |

---

## Installation

### Prerequisites

- Python 3.10+
- Linux / macOS / Windows
- A LinkedIn account
- A Gmail account with [App Password](https://myaccount.google.com/apppasswords) enabled

### 1. Clone or navigate to the project

```bash
cd ~/Desktop/linkedin_automation
```

### 2. Create virtual environment

```bash
python3 -m venv venv
source venv/bin/activate        # Linux/macOS
# venv\Scripts\activate           # Windows
```

### 3. Install dependencies (pip)

```bash
pip install -r requirements.txt
```

Pinned packages in `requirements.txt`:

```
flask==3.1.0
playwright==1.49.1
openpyxl==3.1.5
pandas==2.2.3
requests==2.32.3
python-dotenv==1.0.1
```

### 4. Install Playwright browser

```bash
playwright install chromium
```

If download times out:

```bash
PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT=300000 playwright install chromium
```

---

## Configuration (`.env`)

Create a `.env` file in the project root:

```env
SENDER_EMAIL="your@gmail.com"
SENDER_NAME="Your Full Name"
SENDER_PHONE_NUMBER="+91 1234567890"
ROLE="Software Engineer / AI Developer"
LINKEDIN_LINK="https://www.linkedin.com/in/yourprofile/"
GOOGLE_PASSWORD="your-gmail-app-password"
```

| Variable | Description |
|----------|-------------|
| `SENDER_EMAIL` | Your Gmail address (sender) |
| `SENDER_NAME` | Your name in email signature |
| `SENDER_PHONE_NUMBER` | Phone number in emails |
| `ROLE` | Job role you are applying for (used in search + emails) |
| `LINKEDIN_LINK` | Your LinkedIn profile URL |
| `GOOGLE_PASSWORD` | Gmail **App Password** (16 chars) — not your regular password |

Optional:

```env
HUNTER_API_KEY="your_hunter_io_key"
EMAIL_DELAY_SECONDS=8
```

> **Never commit `.env` to git.** It is already listed in `.gitignore`.

---

## Running the App

### Terminal 1 — Start the web server

```bash
source venv/bin/activate
python app.py
```

Open: **http://localhost:5000**

Use a different port if 5000 is busy:

```bash
python app.py --port 5001
```

### Terminal 2 — LinkedIn login (first time only)

```bash
source venv/bin/activate
python login_manual.py
```

1. Browser opens → log into LinkedIn
2. Complete 2FA if asked
3. Wait until you see your feed
4. Press **Enter** in the terminal

Session is saved to `data/linkedin_session.json`.

---

## Using the Web App

### 1. Check Session
Click **Check Session** — should show "LinkedIn session is active".

### 2. Search Recruiters
- **Job Title** — e.g. `AI Developer` (pre-filled from `.env` ROLE)
- **Industry** — e.g. `Technology`
- **Location** — e.g. `Remote`
- **Max Recruiters** — default 25

Click **Search & Export to Excel**.

### 3. Download Excel
Click **Download Excel** — file saved to `output/recruiter_emails_YYYYMMDD_HHMMSS.xlsx`.

Excel columns: Name, Title, Company, Location, Email, Email Source, Confidence, LinkedIn URL, Alternative Emails.

### 4. Send Emails (one at a time)
1. Upload your resume (PDF/DOC/DOCX)
2. Review email subject and body templates
3. Click **Send** on each recruiter row individually
4. Row shows **Sent** when done

Email template variables: `{name}`, `{first_name}`, `{company}`, `{title}`, `{job_title}`, `{role}`, `{my_name}`, `{my_email}`, `{my_phone}`, `{my_linkedin}`

---

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/` | Web UI |
| `GET` | `/api/session-status` | Check LinkedIn login session |
| `POST` | `/api/login-check` | Try automated LinkedIn login |
| `POST` | `/api/search` | Start recruiter search job |
| `GET` | `/api/status/<job_id>` | Search job progress |
| `GET` | `/api/preview/<job_id>` | View search results JSON |
| `GET` | `/api/download/<job_id>` | Download Excel file |
| `GET` | `/api/env-config` | Read `.env` sender config |
| `GET` | `/api/email-defaults` | Email templates + defaults |
| `POST` | `/api/upload-resume` | Upload resume file |
| `GET` | `/api/resume-status` | Check if resume is uploaded |
| `POST` | `/api/send-email-one` | Send email to **one** recruiter |

### Example: send email to one recruiter

```bash
curl -X POST http://localhost:5000/api/send-email-one \
  -H "Content-Type: application/json" \
  -d '{"search_job_id": "<job_id>", "recruiter_index": 0}'
```

---

## Project Structure

```
linkedin_automation/
├── app.py                  # Flask web server + API routes
├── config.py               # Settings + .env loader
├── login_manual.py         # Manual LinkedIn login helper
├── requirements.txt        # Pinned pip dependencies
├── test_api.py             # API test suite
├── .env                    # Your credentials (not in git)
├── linkedin/
│   ├── scraper.py          # LinkedIn search & profile scraping
│   ├── email_finder.py     # Email extraction logic
│   ├── exporter.py         # Excel file generator
│   └── mailer.py           # Gmail send (one recruiter per call)
├── templates/
│   └── index.html          # Web UI
├── static/
│   └── style.css           # Styles
├── data/
│   ├── linkedin_session.json   # Saved LinkedIn session
│   └── resume/                 # Uploaded resume files
└── output/                 # Generated Excel files
```

---

## Run Tests

```bash
source venv/bin/activate
python test_api.py
```

Tests all modules and API endpoints (including a live single-email send if recruiters with emails are found).

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| `Address already in use` (port 5000) | `python app.py --port 5001` or kill the old process |
| LinkedIn login failed | Run `python login_manual.py` instead of auto login |
| Gmail send failed | Use a Gmail **App Password**, not your regular password |
| Empty recruiter names | LinkedIn changed their layout — re-run search after updates |
| No emails found | Many recruiters hide emails; only public contact info is captured |

---

## Important Disclaimer

- Use this tool **responsibly** and respect [LinkedIn's Terms of Service](https://www.linkedin.com/legal/user-agreement).
- Do not spam recruiters. Send thoughtful, personalized emails only to relevant contacts.
- Automated scraping may be blocked by LinkedIn. Manual login and reasonable search limits (25 profiles) are recommended.
- Store credentials only in `.env` — never share or commit them.

---

## License

Personal/educational use. Built for streamlining job seeker outreach to hiring recruiters.