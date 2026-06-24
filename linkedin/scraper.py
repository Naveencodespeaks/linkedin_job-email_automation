import json
import re
import time
import urllib.parse
from typing import Callable, Optional

from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright

from config import (
    COOKIES_FILE,
    HUNTER_API_KEY,
    LINKEDIN_BASE_URL,
    PROFILE_DELAY_MS,
    SEARCH_DELAY_MS,
    SESSION_FILE,
)
from linkedin.email_finder import resolve_email


class LinkedInScraper:
    def __init__(self, headless: bool = True):
        self.headless = headless
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self._playwright = None

    def __enter__(self):
        self._playwright = sync_playwright().start()
        self.browser = self._playwright.chromium.launch(
            headless=self.headless,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context_kwargs = {
            "viewport": {"width": 1280, "height": 900},
            "user_agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
        }
        if SESSION_FILE.exists():
            context_kwargs["storage_state"] = str(SESSION_FILE)
        elif COOKIES_FILE.exists():
            context_kwargs["storage_state"] = {"cookies": self._load_legacy_cookies(), "origins": []}

        self.context = self.browser.new_context(**context_kwargs)
        self.page = self.context.new_page()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.browser:
            self.browser.close()
        if self._playwright:
            self._playwright.stop()

    def _load_legacy_cookies(self) -> list:
        with open(COOKIES_FILE, "r") as f:
            return json.load(f)

    def save_session(self) -> None:
        if not self.context:
            return
        SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
        self.context.storage_state(path=str(SESSION_FILE))

    def has_saved_session(self) -> bool:
        return SESSION_FILE.exists() or COOKIES_FILE.exists()

    def _has_auth_cookie(self) -> bool:
        if not self.context:
            return False
        cookies = self.context.cookies()
        return any(c.get("name") == "li_at" and c.get("value") for c in cookies)

    def is_logged_in(self) -> bool:
        try:
            self.page.goto(f"{LINKEDIN_BASE_URL}/feed/", wait_until="domcontentloaded", timeout=30000)
            time.sleep(2)
        except Exception:
            return False

        url = self.page.url.lower()
        if any(token in url for token in ("login", "checkpoint", "challenge", "uas/login")):
            return False

        if self._has_auth_cookie():
            return True

        return (
            self.page.locator("nav.global-nav, .global-nav, #global-nav").count() > 0
            or self.page.locator('button[aria-label*="Navigation menu"]').count() > 0
        )

    def _detect_login_failure(self) -> str:
        url = self.page.url.lower()
        if "checkpoint" in url:
            return (
                "LinkedIn requires 2FA or security verification. "
                "Run: python login_manual.py"
            )
        if "challenge" in url or "captcha" in url:
            return (
                "LinkedIn showed a CAPTCHA challenge. "
                "Run: python login_manual.py"
            )

        error_selectors = [
            "#error-for-password",
            "#error-for-username",
            ".form__label--error",
            ".alert-content",
            '[data-test-error]',
        ]
        for selector in error_selectors:
            loc = self.page.locator(selector).first
            if loc.count() > 0:
                text = loc.inner_text().strip()
                if text:
                    return f"LinkedIn error: {text}"

        if "login" in url:
            return (
                "Automated login blocked by LinkedIn. "
                "Use manual login instead: python login_manual.py"
            )

        return "Login failed. Use manual login: python login_manual.py"

    def login(self, email: str, password: str) -> dict:
        try:
            self.page.goto(f"{LINKEDIN_BASE_URL}/login", wait_until="domcontentloaded", timeout=30000)
            time.sleep(2)
        except Exception as e:
            return {"success": False, "message": f"Could not reach LinkedIn: {e}"}

        if self.is_logged_in():
            self.save_session()
            return {"success": True, "message": "Already logged in (session restored)"}

        email_input = self.page.locator(
            'input[name="session_key"], input#username, input[autocomplete="username"]'
        ).first
        password_input = self.page.locator(
            'input[name="session_password"], input#password, input[autocomplete="current-password"]'
        ).first

        if email_input.count() == 0:
            if self.is_logged_in():
                self.save_session()
                return {"success": True, "message": "Logged in successfully"}
            return {"success": False, "message": self._detect_login_failure()}

        email_input.fill(email)
        password_input.fill(password)
        self.page.locator(
            'button[type="submit"], button[data-litms-control-urn="login-submit"]'
        ).first.click()

        try:
            self.page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            time.sleep(5)

        if self.is_logged_in():
            self.save_session()
            return {"success": True, "message": "Logged in successfully"}

        return {"success": False, "message": self._detect_login_failure()}

    def build_search_url(self, keywords: str, location: str = "") -> str:
        params = {"keywords": keywords, "origin": "GLOBAL_SEARCH_HEADER"}
        if location:
            params["location"] = location
        query = urllib.parse.urlencode(params)
        return f"{LINKEDIN_BASE_URL}/search/results/people/?{query}"

    def build_job_search_url(
        self, keywords: str, location: str = "", time_filter_code: str = ""
    ) -> str:
        params = {"keywords": keywords, "origin": "JOB_SEARCH_PAGE_SEARCH_BUTTON"}
        if location:
            params["location"] = location
        if time_filter_code:
            params["f_TPR"] = time_filter_code
        query = urllib.parse.urlencode(params)
        return f"{LINKEDIN_BASE_URL}/jobs/search/?{query}"

    def search_recruiters(
        self,
        job_title: str = "",
        industry: str = "",
        location: str = "",
        max_results: int = 25,
        time_period: str = "24h",
        time_filter_code: str = "",
        progress_callback: Optional[Callable[[str, int, int], None]] = None,
    ) -> list[dict]:
        keywords_parts = ["recruiter", "hiring"]
        if job_title:
            keywords_parts.append(job_title)
        if industry:
            keywords_parts.append(industry)
        keywords = " ".join(keywords_parts)

        recruiters: list[dict] = []
        seen_keys: set[str] = set()

        if time_filter_code:
            if progress_callback:
                progress_callback("Searching recent job posts for recruiters...", 0, max_results)

            job_url = self.build_job_search_url(keywords, location, time_filter_code)
            self.page.goto(job_url, wait_until="domcontentloaded")
            time.sleep(SEARCH_DELAY_MS / 1000)

            job_urls = self._collect_job_urls(max_results)
            for idx, url in enumerate(job_urls):
                if progress_callback:
                    progress_callback(
                        f"Scanning job post {idx + 1}/{len(job_urls)}",
                        idx + 1,
                        max_results,
                    )
                recruiter = self._scrape_job_for_recruiter(url, job_title)
                if recruiter:
                    key = recruiter.get("email") or recruiter.get("linkedin_url", "")
                    if key and key not in seen_keys:
                        seen_keys.add(key)
                        recruiter["time_period"] = time_period
                        recruiters.append(recruiter)
                time.sleep(PROFILE_DELAY_MS / 1000)

        if len(recruiters) < max_results:
            if progress_callback:
                progress_callback("Searching recruiter profiles on LinkedIn...", 0, max_results)

            search_url = self.build_search_url(keywords, location)
            self.page.goto(search_url, wait_until="domcontentloaded")
            time.sleep(SEARCH_DELAY_MS / 1000)

            profile_urls = self._collect_profile_urls(max_results - len(recruiters))
            for idx, url in enumerate(profile_urls):
                if progress_callback:
                    progress_callback(
                        f"Scanning profile {idx + 1}/{len(profile_urls)}",
                        len(recruiters) + idx + 1,
                        max_results,
                    )
                recruiter = self._scrape_profile(url)
                if recruiter:
                    key = recruiter.get("email") or recruiter.get("linkedin_url", "")
                    if key and key not in seen_keys:
                        seen_keys.add(key)
                        recruiter["time_period"] = time_period
                        recruiters.append(recruiter)
                time.sleep(PROFILE_DELAY_MS / 1000)

        return recruiters[:max_results]

    def _collect_job_urls(self, max_results: int) -> list[str]:
        urls = []
        seen = set()
        scroll_attempts = 0

        while len(urls) < max_results and scroll_attempts < 12:
            links = self.page.locator(
                'a[href*="/jobs/view/"], a.base-card__full-link[href*="/jobs/"]'
            ).all()
            for link in links:
                href = link.get_attribute("href") or ""
                match = re.search(r"(/jobs/view/\d+)", href)
                if not match:
                    continue
                clean = f"{LINKEDIN_BASE_URL}{match.group(1)}/"
                if clean not in seen:
                    seen.add(clean)
                    urls.append(clean)
                    if len(urls) >= max_results:
                        break

            if len(urls) >= max_results:
                break

            self.page.evaluate("window.scrollBy(0, window.innerHeight)")
            time.sleep(1.5)
            scroll_attempts += 1

        return urls[:max_results]

    def _scrape_job_for_recruiter(self, job_url: str, job_title: str = "") -> Optional[dict]:
        try:
            self.page.goto(job_url, wait_until="domcontentloaded")
            time.sleep(2)
        except Exception:
            return None

        company = self._get_text([
            ".job-details-jobs-unified-top-card__company-name a",
            ".jobs-unified-top-card__company-name a",
            "a[data-tracking-control-name='public_jobs_topcard-org-name']",
        ])
        title = self._get_text([
            ".job-details-jobs-unified-top-card__job-title h1",
            ".jobs-unified-top-card__job-title h1",
            "h1.t-24",
        ]) or job_title

        page_text = self.page.inner_text("body")[:10000]
        profile_url = ""

        for link in self.page.locator('a[href*="/in/"]').all()[:8]:
            href = link.get_attribute("href") or ""
            match = re.search(r"(/in/[^/?#]+)", href)
            if match:
                slug = match.group(1).split("/")[-1]
                if slug not in ("me", "login"):
                    profile_url = f"{LINKEDIN_BASE_URL}/in/{slug}/"
                    break

        if profile_url:
            recruiter = self._scrape_profile(profile_url)
            if recruiter:
                recruiter["company"] = recruiter.get("company") or company
                recruiter["title"] = recruiter.get("title") or title or "Recruiter"
                return recruiter

        email_result = resolve_email(
            name="Hiring Manager",
            company=company,
            profile_text=page_text,
            hunter_api_key=HUNTER_API_KEY,
        )
        if email_result["email"]:
            return {
                "name": "",
                "title": title or "Recruiter",
                "company": company,
                "location": "",
                "email": email_result["email"],
                "email_source": email_result["source"],
                "confidence": email_result["confidence"],
                "alternative_emails": email_result["alternatives"],
                "linkedin_url": job_url,
            }
        return None

    def _collect_profile_urls(self, max_results: int) -> list[str]:
        urls = []
        seen = set()
        scroll_attempts = 0

        while len(urls) < max_results and scroll_attempts < 15:
            links = self.page.locator('a[href*="/in/"]').all()
            for link in links:
                href = link.get_attribute("href") or ""
                match = re.search(r"(https?://[^/]+)?/in/([^/?#]+)", href)
                if not match:
                    continue
                profile_slug = match.group(2)
                if profile_slug in ("me", "login"):
                    continue
                clean_url = f"{LINKEDIN_BASE_URL}/in/{profile_slug}/"
                if clean_url not in seen:
                    seen.add(clean_url)
                    urls.append(clean_url)
                    if len(urls) >= max_results:
                        break

            if len(urls) >= max_results:
                break

            self.page.evaluate("window.scrollBy(0, window.innerHeight)")
            time.sleep(1.5)
            scroll_attempts += 1

        return urls[:max_results]

    def _scrape_profile(self, profile_url: str) -> Optional[dict]:
        try:
            self.page.goto(profile_url, wait_until="domcontentloaded")
            time.sleep(2)
            try:
                self.page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
        except Exception:
            return None

        name = self._get_text([
            "h1.text-heading-xlarge",
            "h1.inline.t-24",
            "h1.inline",
            "[data-anonymize='person-name']",
            ".pv-text-details__left-panel h1",
            "section.artdeco-card h1",
            "main h1",
            "h1",
        ])
        if not name:
            name = self._name_from_page_title(profile_url)

        title = self._get_text([
            ".text-body-medium.break-words",
            "div.text-body-medium.break-words",
            ".pv-text-details__left-panel .text-body-medium",
            "div.ph5 div.text-body-medium",
            "[data-generated-suggestion-target]",
        ])

        company = self._extract_company()
        location = self._get_text([
            ".text-body-small.inline.t-black--light.break-words",
            "span.text-body-small",
            ".pv-text-details__left-panel .text-body-small",
        ])

        contact_text = self._get_contact_info_text()
        page_text = self.page.inner_text("body")[:8000]

        email_result = resolve_email(
            name=name,
            company=company,
            profile_text=contact_text + " " + page_text,
            hunter_api_key=HUNTER_API_KEY,
        )

        return {
            "name": name,
            "title": title,
            "company": company,
            "location": location,
            "email": email_result["email"],
            "email_source": email_result["source"],
            "confidence": email_result["confidence"],
            "alternative_emails": email_result["alternatives"],
            "linkedin_url": profile_url,
        }

    def _get_text(self, selectors: list[str]) -> str:
        for selector in selectors:
            loc = self.page.locator(selector).first
            if loc.count() > 0:
                text = loc.inner_text().strip()
                if text and len(text) < 200:
                    return text
        return ""

    def _name_from_page_title(self, profile_url: str) -> str:
        page_title = self.page.title() or ""
        if "|" in page_title:
            candidate = page_title.split("|")[0].strip()
            if candidate and "linkedin" not in candidate.lower():
                return candidate

        slug_match = re.search(r"/in/([^/?#]+)", profile_url)
        if slug_match:
            slug = slug_match.group(1)
            slug = re.sub(r"-\d+$", "", slug)
            slug = slug.replace("-", " ")
            if slug and not slug.isdigit():
                return slug.title()
        return ""

    def _extract_company(self) -> str:
        experience_section = self.page.locator("#experience")
        if experience_section.count() > 0:
            parent = experience_section.locator("xpath=../..")
            items = parent.locator("span[aria-hidden='true']").all()
            for item in items[:3]:
                text = item.inner_text().strip()
                if text and len(text) > 2 and "experience" not in text.lower():
                    return text.split("\n")[0]

        company_link = self.page.locator('a[data-field="experience_company_logo"]').first
        if company_link.count() > 0:
            return company_link.inner_text().strip().split("\n")[0]

        top_card = self._get_text([
            "button[aria-label*='company'] span",
            ".pv-text-details__right-panel-item-text",
        ])
        return top_card

    def _get_contact_info_text(self) -> str:
        contact_text = ""
        try:
            contact_btn = self.page.locator(
                "a#top-card-text-details-contact-info, "
                "a[href*='contact-info'], "
                "button:has-text('Contact info')"
            ).first
            if contact_btn.count() > 0:
                contact_btn.click()
                time.sleep(1.5)
                modal = self.page.locator(
                    "div.artdeco-modal, section.artdeco-modal, div[role='dialog']"
                ).first
                if modal.count() > 0:
                    contact_text = modal.inner_text()
                self.page.keyboard.press("Escape")
        except Exception:
            pass
        return contact_text