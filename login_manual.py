"""Log into LinkedIn in a real browser window and save your session."""

from linkedin.scraper import LinkedInScraper

if __name__ == "__main__":
    print("=" * 60)
    print("  LinkedIn Manual Login")
    print("=" * 60)
    print()
    print("A browser window will open. Please:")
    print("  1. Log into LinkedIn (complete 2FA/CAPTCHA if asked)")
    print("  2. Wait until you see your LinkedIn feed/home page")
    print("  3. Come back here and press Enter")
    print()

    with LinkedInScraper(headless=False) as scraper:
        scraper.page.goto("https://www.linkedin.com/login")
        input("Press Enter after you are logged in and on the feed page...")

        if scraper.is_logged_in():
            scraper.save_session()
            print()
            print("Session saved successfully!")
            print("You can now use the web app — click 'Check Session' (no password needed).")
        else:
            print()
            print("Login not detected. Make sure you completed 2FA and reached the feed.")
            print("Run this script again if needed.")