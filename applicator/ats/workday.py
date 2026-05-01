"""
Workday ATS adapter.

Workday is complex: Angular SPA, multi-step forms, Cloudflare, requires account creation.
Enable with --include-workday flag. Expect CAPTCHA pauses and manual steps.
"""
from ..resume import ResumeData
from ..scraper import JobListing
from ..matcher import MatchResult
from ..account import ensure_account
from ..utils import random_delay, check_for_captcha, prompt_captcha_solve


def apply(page, job: JobListing, resume: ResumeData, match: MatchResult, config: dict, resume_pdf_path: str) -> bool:
    applicant = config["applicant"]

    from urllib.parse import urlparse
    domain = urlparse(job.url).netloc
    creds = ensure_account(domain, config)

    print(f"[workday] Navigating to: {job.url}")
    page.goto(job.url, wait_until="domcontentloaded", timeout=45000)
    random_delay(3, 6)

    if check_for_captcha(page):
        should_continue = prompt_captcha_solve(job.url)
        if not should_continue:
            return False

    try:
        sign_in = page.locator("button:has-text('Sign In'), a:has-text('Sign In')").first
        if sign_in.is_visible(timeout=3000):
            sign_in.click()
            random_delay(2, 4)
            page.fill("input[type='email'], input[name*='email']", creds["email"])
            random_delay(0.3, 0.6)
            page.fill("input[type='password']", creds["password"])
            random_delay(0.3, 0.6)
            page.locator("button[type='submit']").click()
            random_delay(3, 6)
    except Exception as e:
        print(f"[workday] Sign-in step failed: {e}")

    try:
        apply_btn = page.locator("button:has-text('Apply'), a:has-text('Apply Now')").first
        if apply_btn.is_visible(timeout=5000):
            apply_btn.click()
            random_delay(3, 5)
    except Exception:
        pass

    try:
        page.wait_for_selector("[data-automation-id='email'], input[name*='email']", timeout=15000)
        page.fill("[data-automation-id='email']", applicant["email"] or resume.email)
        random_delay(0.3, 0.6)
    except Exception as e:
        print(f"[workday] Could not find email field: {e}")

    try:
        file_input = page.locator("input[type='file']").first
        if file_input.is_visible(timeout=5000):
            file_input.set_input_files(resume_pdf_path)
            print("[workday] Resume uploaded")
            random_delay(3, 6)
    except Exception as e:
        print(f"[workday] Resume upload failed: {e}")

    print("\n[workday] Workday multi-step form requires manual assistance.")
    print("Please complete the remaining steps in the browser, then press Enter when done (or 'skip' to skip):")
    response = input().strip().lower()
    if response == "skip":
        return False

    return True
