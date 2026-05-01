import re

from ..resume import ResumeData
from ..scraper import JobListing
from ..matcher import MatchResult
from ..utils import random_delay, check_for_captcha, prompt_captcha_solve


# Maps keywords found in field labels/names to resume attributes
FIELD_HEURISTICS = [
    (["first", "fname", "given"],                          "first_name"),
    (["last", "lname", "surname", "family"],               "last_name"),
    (["full name", "fullname", "your name"],               "full_name"),
    (["email", "e-mail"],                                  "email"),
    (["phone", "mobile", "cell", "telephone"],             "phone"),
    (["linkedin", "linked in"],                            "linkedin_url"),
    (["github", "git hub"],                                "github_url"),
    (["portfolio", "website", "personal site"],            "portfolio_url"),
    (["location", "city", "where are you"],                "location"),
]


def _get_resume_value(field_key: str, resume: ResumeData, config: dict) -> str:
    applicant = config.get("applicant", {})
    mapping = {
        "first_name":     applicant.get("first_name") or resume.first_name,
        "last_name":      applicant.get("last_name") or resume.last_name,
        "full_name":      f"{applicant.get('first_name') or resume.first_name} {applicant.get('last_name') or resume.last_name}".strip(),
        "email":          applicant.get("email") or resume.email,
        "phone":          applicant.get("phone") or resume.phone,
        "linkedin_url":   applicant.get("linkedin_url") or resume.linkedin_url,
        "github_url":     applicant.get("github_url") or resume.github_url,
        "portfolio_url":  applicant.get("portfolio_url") or resume.portfolio_url,
        "location":       applicant.get("location") or resume.location,
    }
    return mapping.get(field_key, "")


def _match_field(label: str, name: str) -> str | None:
    combined = (label + " " + name).lower()
    for keywords, field_key in FIELD_HEURISTICS:
        if any(kw in combined for kw in keywords):
            return field_key
    return None


def _extract_form_fields(page) -> list[dict]:
    return page.evaluate("""() => {
        const inputs = Array.from(document.querySelectorAll(
            'input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=reset]):not([type=checkbox]):not([type=radio]), textarea, select'
        ));
        return inputs.slice(0, 30).map(el => {
            const id = el.id || '';
            let label = '';
            if (id) {
                const labelEl = document.querySelector(`label[for="${id}"]`);
                if (labelEl) label = labelEl.textContent.trim();
            }
            if (!label) {
                const parent = el.closest('label, div, p');
                if (parent) {
                    const clone = parent.cloneNode(true);
                    clone.querySelectorAll('input, textarea, select').forEach(e => e.remove());
                    label = clone.textContent.trim().slice(0, 80);
                }
            }
            return {
                tag: el.tagName.toLowerCase(),
                type: el.type || '',
                name: el.name || '',
                id: id,
                placeholder: el.placeholder || '',
                label: label,
                selector: id ? `#${id}` : (el.name ? `[name="${el.name}"]` : '')
            };
        }).filter(f => f.selector);
    }""")


def apply(page, job: JobListing, resume: ResumeData, match: MatchResult, config: dict, resume_pdf_path: str, **kwargs) -> bool:
    print(f"[generic] Navigating to: {job.url}")
    page.goto(job.url, wait_until="domcontentloaded", timeout=30000)
    random_delay(2, 4)

    try:
        apply_btn = page.locator("a:has-text('Apply'), button:has-text('Apply')").first
        if apply_btn.is_visible(timeout=3000):
            apply_btn.click()
            random_delay(2, 4)
    except Exception:
        pass

    if check_for_captcha(page):
        if not prompt_captcha_solve(job.url):
            return False

    fields = _extract_form_fields(page)
    if not fields:
        print("[generic] No form fields found")
        return False

    print(f"[generic] Found {len(fields)} fields, filling via heuristic matching...")

    for f in fields:
        if f["type"] == "file":
            continue

        field_key = _match_field(f["label"], f["name"] + " " + f["placeholder"])
        if not field_key:
            continue

        value = _get_resume_value(field_key, resume, config)
        if not value:
            continue

        try:
            el = page.locator(f["selector"]).first
            if not el.is_visible(timeout=2000):
                continue
            if f["tag"] == "select":
                el.select_option(label=value)
            else:
                el.click()
                random_delay(0.1, 0.3)
                el.fill(value)
            random_delay(0.2, 0.5)
        except Exception:
            pass

    for f in fields:
        if f["type"] == "file" and f["selector"]:
            try:
                page.locator(f["selector"]).set_input_files(resume_pdf_path)
                print("[generic] Resume uploaded")
                random_delay(1, 2)
            except Exception:
                pass

    try:
        submit = page.locator("button[type='submit'], input[type='submit']").first
        submit.scroll_into_view_if_needed()
        random_delay(0.5, 1.0)
        submit.click()
        page.wait_for_url(re.compile(r"confirm|thank|success|submitted", re.IGNORECASE), timeout=15000)
        print("[generic] Application submitted")
        return True
    except Exception as e:
        if any(kw in page.url.lower() for kw in ("confirm", "thank", "success")):
            return True
        print(f"[generic] Submit uncertain: {e}")
        return False
