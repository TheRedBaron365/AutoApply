import re

from ..resume import ResumeData
from ..scraper import JobListing
from ..matcher import MatchResult
from ..utils import random_delay, check_for_captcha, prompt_captcha_solve


def _type_field(page, selector: str, value: str) -> bool:
    try:
        el = page.locator(selector).first
        if not el.is_visible(timeout=3000):
            return False
        el.click()
        random_delay(0.1, 0.3)
        el.fill(value)
        return True
    except Exception:
        return False


def apply(page, job: JobListing, resume: ResumeData, match: MatchResult, config: dict, resume_pdf_path: str) -> bool:
    apply_url = job.url
    if not apply_url.endswith("/apply"):
        apply_url = apply_url.rstrip("/") + "/apply"

    print(f"[lever] Navigating to: {apply_url}")
    page.goto(apply_url, wait_until="domcontentloaded", timeout=30000)
    random_delay(2, 4)

    if check_for_captcha(page):
        should_continue = prompt_captcha_solve(apply_url)
        if not should_continue:
            return False

    applicant = config["applicant"]

    _type_field(page, "input[name='name']", f"{applicant['first_name']} {applicant['last_name']}".strip() or resume.full_name)
    random_delay(0.2, 0.5)
    _type_field(page, "input[name='email']", applicant["email"] or resume.email)
    random_delay(0.2, 0.5)
    _type_field(page, "input[name='phone']", applicant["phone"] or resume.phone)
    random_delay(0.2, 0.5)

    org = applicant.get("location", "") or resume.location
    if org:
        _type_field(page, "input[name='org']", org)
        random_delay(0.2, 0.4)

    linkedin = applicant.get("linkedin_url") or resume.linkedin_url
    if linkedin:
        _type_field(page, "input[name='urls[LinkedIn]']", linkedin)
        random_delay(0.2, 0.4)

    github = applicant.get("github_url") or resume.github_url
    if github:
        for selector in ["input[name='urls[GitHub]']", "input[placeholder*='GitHub']"]:
            if _type_field(page, selector, github):
                break
        random_delay(0.2, 0.4)

    try:
        file_input = page.locator("input[type='file']").first
        if file_input.is_visible(timeout=3000):
            file_input.set_input_files(resume_pdf_path)
            print("[lever] Resume uploaded")
            random_delay(1, 2)
    except Exception as e:
        print(f"[lever] Resume upload failed: {e}")

    random_delay(0.5, 1.0)

    try:
        submit = page.locator("button[type='submit'], input[type='submit']").first
        submit.scroll_into_view_if_needed()
        random_delay(0.5, 1.0)
        submit.click()
        page.wait_for_url(re.compile(r"thanks|confirmation|success|submitted", re.IGNORECASE), timeout=15000)
        print("[lever] Application submitted successfully")
        return True
    except Exception as e:
        page_url = page.url
        if any(kw in page_url.lower() for kw in ("thanks", "confirm", "success", "submitted")):
            print("[lever] Application submitted (confirmed via URL)")
            return True
        print(f"[lever] Submit may have failed: {e}")
        return False
