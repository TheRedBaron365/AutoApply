import re

from ..resume import ResumeData
from ..scraper import JobListing
from ..matcher import MatchResult
from ..utils import random_delay, check_for_captcha, prompt_captcha_solve


def _fill(page, selectors, value: str, label: str) -> bool:
    if isinstance(selectors, str):
        selectors = [selectors]
    for sel in selectors:
        try:
            el = page.locator(sel).first
            el.wait_for(state="attached", timeout=3000)
            el.scroll_into_view_if_needed(timeout=2000)
            el.click(timeout=2000)
            random_delay(0.1, 0.2)
            el.fill(value, timeout=2000)
            print(f"  [field] {label}: filled")
            return True
        except Exception:
            continue
    return False


def _fill_by_label(page, keywords: list, value: str, label: str) -> bool:
    try:
        inputs = page.locator("input[type='text'], input[type='email'], input[type='tel'], input[type='url'], input:not([type])").all()
        for inp in inputs:
            inp_id      = inp.get_attribute("id") or ""
            lbl_text    = ""
            if inp_id:
                try:
                    lbl_text = page.locator(f"label[for='{inp_id}']").inner_text(timeout=500).lower()
                except Exception:
                    pass
            combined = " ".join([
                lbl_text,
                (inp.get_attribute("placeholder") or "").lower(),
                (inp.get_attribute("name") or "").lower(),
                inp_id.lower(),
            ])
            if any(kw in combined for kw in keywords):
                try:
                    inp.scroll_into_view_if_needed(timeout=2000)
                    inp.click(timeout=2000)
                    random_delay(0.1, 0.2)
                    inp.fill(value, timeout=2000)
                    print(f"  [field] {label}: filled (label scan)")
                    return True
                except Exception:
                    continue
    except Exception:
        pass
    print(f"  [field] {label}: not found")
    return False


def _smart_fill(page, id_selectors, label_keywords, value, label):
    """Try id/name selectors first, then fall back to label scan."""
    if not _fill(page, id_selectors, value, label):
        _fill_by_label(page, label_keywords, value, label)


def apply(page, job: JobListing, resume: ResumeData, match: MatchResult, config: dict, resume_pdf_path: str) -> bool:
    apply_url = job.url.rstrip("/")
    if apply_url.endswith("/apply"):
        apply_url = apply_url[:-6]
    if "job-boards.greenhouse.io" not in apply_url:
        apply_url = apply_url.replace("boards.greenhouse.io", "job-boards.greenhouse.io")

    print(f"[greenhouse] Navigating to: {apply_url}")
    try:
        page.goto(apply_url, wait_until="domcontentloaded", timeout=30000)
    except Exception as e:
        print(f"[greenhouse] Navigation failed: {e}")
        return False

    random_delay(2, 3)

    try:
        _ = page.url
    except Exception:
        print("[greenhouse] Page closed — skipping.")
        return False

    if check_for_captcha(page):
        should_continue = prompt_captcha_solve(apply_url)
        if not should_continue:
            return False
        random_delay(1, 2)

    try:
        page.wait_for_selector(
            "#application-form, form[id*='application'], input#first_name, input[name='first_name']",
            timeout=10000,
        )
    except Exception:
        print("[greenhouse] Application form not found — skipping.")
        return False

    try:
        page.locator("#application-form, form[id*='application']").first.scroll_into_view_if_needed(timeout=3000)
    except Exception:
        pass
    random_delay(0.5, 1.0)

    applicant = config["applicant"]
    first = applicant.get("first_name") or resume.first_name
    last  = applicant.get("last_name")  or resume.last_name
    email = applicant.get("email")      or resume.email
    phone = applicant.get("phone")      or resume.phone

    _smart_fill(page, ["input#first_name", "input[name='first_name']"],
                ["first name", "first_name"], first, "first_name")
    random_delay(0.2, 0.4)

    _smart_fill(page, ["input#last_name", "input[name='last_name']"],
                ["last name", "last_name"], last, "last_name")
    random_delay(0.2, 0.4)

    _fill(page, ["input#preferred_name", "input[name='preferred_name']"], first, "preferred_name")
    random_delay(0.2, 0.4)

    _smart_fill(page, ["input#email", "input[name='email']", "input[type='email']"],
                ["email"], email, "email")
    random_delay(0.2, 0.4)

    _smart_fill(page, ["input#phone", "input[name='phone']", "input[type='tel']"],
                ["phone", "mobile", "telephone"], phone, "phone")
    random_delay(0.2, 0.4)

    _fill(page, ["input#country", "input[name='country']"], "United States", "country")
    random_delay(0.2, 0.4)

    website = applicant.get("portfolio_url") or applicant.get("github_url") or ""
    if website:
        _smart_fill(page, ["input#website", "input[name='website']", "input[id*='website']"],
                    ["website", "portfolio", "personal site"], website, "website")
        random_delay(0.2, 0.4)

    linkedin = applicant.get("linkedin_url") or resume.linkedin_url or ""
    if linkedin:
        _smart_fill(page,
                    ["input#linkedin_profile", "input[name='linkedin_profile']",
                     "input[id*='linkedin']", "input[name*='linkedin']",
                     "input[placeholder*='LinkedIn' i]"],
                    ["linkedin"], linkedin, "linkedin")
        random_delay(0.2, 0.4)

    github = applicant.get("github_url") or resume.github_url or ""
    if github:
        _smart_fill(page,
                    ["input#github", "input[name='github']", "input[id*='github']",
                     "input[placeholder*='GitHub' i]"],
                    ["github"], github, "github")
        random_delay(0.2, 0.4)

    # Resume upload (first file input)
    try:
        file_inputs = page.locator("input[type='file']").all()
        if file_inputs:
            file_inputs[0].wait_for(state="attached", timeout=5000)
            file_inputs[0].set_input_files(resume_pdf_path)
            print(f"  [field] resume: uploaded ({resume_pdf_path.split('/')[-1]})")
            random_delay(1, 2)
    except Exception as e:
        print(f"  [field] resume: upload failed ({e})")

    _fill_selects_and_checkboxes(page, applicant)
    random_delay(0.5, 1.0)

    # Submit
    try:
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        random_delay(1, 1.5)
        submit = page.locator(
            "button:has-text('Submit Application'), "
            "input[type='submit'], button[type='submit'], "
            "button:has-text('Submit'), button:has-text('Apply Now'), button:has-text('Apply')"
        ).first
        submit.wait_for(state="visible", timeout=15000)
        submit.scroll_into_view_if_needed()
        random_delay(0.5, 1.0)
        print("[greenhouse] Clicking submit...")
        submit.click()
    except Exception as e:
        print(f"[greenhouse] Submit button error: {e}")
        return False

    # Wait for confirmation — URL change or in-page message
    try:
        page.wait_for_url(re.compile(r"confirmation|thank|success", re.IGNORECASE), timeout=8000)
        print("[greenhouse] Application submitted (URL confirmed)")
        return True
    except Exception:
        pass

    try:
        if any(kw in page.url.lower() for kw in ("confirm", "thank", "success")):
            print("[greenhouse] Application submitted (URL confirmed)")
            return True
    except Exception:
        pass

    try:
        success = page.locator(
            "[class*='confirmation'], [class*='success-message'], [class*='thank'], "
            "[class*='submitted']"
        ).first
        if success.is_visible(timeout=5000):
            print("[greenhouse] Application submitted (in-page confirmation)")
            return True
    except Exception:
        pass

    print("[greenhouse] Submit status unknown — form may have been submitted, check manually")
    return False


# Question label → (answer_type, option_fragments_to_try_in_order)
# answer_type: "yes" | "no" | "decline" | "not_veteran" | "no_disability"
_SELECT_RULES = [
    # Work authorization — always Yes (US citizen)
    (["authorized to work", "legally authorized", "eligible to work", "right to work",
      "work in the country", "work authorization"],
     "yes", ["yes"]),

    # Sponsorship — always No
    (["sponsorship", "require.*sponsor", "need.*sponsor", "sponsor.*work",
      "visa", "work permit", "extend.*work"],
     "no", ["no", "will not", "not require", "do not"]),

    # Office / relocation / in-person — Yes
    (["days per week", "office", "onsite", "on-site", "in person", "in-person",
      "relocat", "hybrid", "commute"],
     "yes", ["yes"]),

    # Transgender — No
    (["transgender"],
     "no", ["no", "i don't identify", "do not identify"]),

    # Disability — No
    (["disability", "chronic condition", "substantially limits"],
     "no_disability", ["no, i", "no disability", "do not have", "none of"]),

    # Veteran — Not a protected veteran
    (["veteran", "armed forces", "military service", "protected veteran"],
     "not_veteran", ["not a protected", "i am not", "no, i", "none of"]),

    # Decline all other demographic/EEO questions
    (["gender", "race", "ethnic", "sexual orientation", "hispanic", "latino",
      "racial", "demographic", "self-identif"],
     "decline", ["decline", "prefer not", "don't wish", "do not wish",
                 "choose not", "not to answer", "not provided", "i don't"]),
]

_DECLINE_OPTION_FRAGMENTS = [
    "decline", "prefer not", "don't wish", "do not wish",
    "choose not", "i don't", "not to answer", "not provided",
]


def _get_label_for_select(sel, page) -> str:
    try:
        sel_id = sel.get_attribute("id") or ""
        if sel_id:
            lbl = page.locator(f"label[for='{sel_id}']")
            return lbl.inner_text(timeout=500).lower()
    except Exception:
        pass
    # Walk up to the nearest containing div/fieldset and grab its text
    try:
        return sel.evaluate(
            """el => {
                let p = el.parentElement;
                for (let i = 0; i < 4; i++) {
                    if (!p) break;
                    const lbl = p.querySelector('label, legend, h4, h3');
                    if (lbl) return lbl.innerText.toLowerCase();
                    p = p.parentElement;
                }
                return '';
            }"""
        )
    except Exception:
        return ""


def _pick_option(sel, fragments: list) -> bool:
    """Pick the first option whose text contains any fragment."""
    try:
        options = sel.locator("option").all()
        for frag in fragments:
            for opt in options:
                txt = (opt.inner_text(timeout=300) or "").lower()
                val = opt.get_attribute("value") or ""
                if frag in txt or frag in val.lower():
                    sel.select_option(val or txt)
                    return True
    except Exception:
        pass
    return False


def _fill_selects_and_checkboxes(page, applicant: dict) -> None:
    try:
        for sel in page.locator("select").all():
            if not sel.is_visible(timeout=800):
                continue
            label = _get_label_for_select(sel, page)

            matched = False
            for keywords, answer_type, fragments in _SELECT_RULES:
                if any(re.search(kw, label) for kw in keywords):
                    picked = _pick_option(sel, fragments)
                    if not picked:
                        # fallback: for yes→first, for no/decline→last
                        if answer_type == "yes":
                            picked = _pick_first_nonempty(sel)
                        else:
                            picked = _pick_last_nonempty(sel)
                    print(f"  [select] {label[:50].strip() or '(unlabeled)'} → {answer_type}")
                    matched = True
                    break

            if not matched:
                # Unknown question — log it and skip rather than guess wrong
                print(f"  [select] UNRECOGNIZED: '{label[:60].strip()}' — left blank (review manually)")

            random_delay(0.1, 0.3)
    except Exception:
        pass

    try:
        for cb in page.locator("input[type='checkbox']").all():
            if not cb.is_visible(timeout=500):
                continue
            label_text = ""
            try:
                cb_id = cb.get_attribute("id") or ""
                if cb_id:
                    label_text = page.locator(f"label[for='{cb_id}']").inner_text(timeout=500).lower()
            except Exception:
                pass
            if any(kw in label_text for kw in ("agree", "consent", "confirm", "acknowledge", "terms")):
                if not cb.is_checked():
                    cb.click()
                    random_delay(0.1, 0.3)
    except Exception:
        pass


def _pick_first_nonempty(sel) -> bool:
    try:
        options = sel.locator("option").all()
        non_empty = [o for o in options if o.get_attribute("value") not in ("", None)]
        if non_empty:
            sel.select_option(non_empty[0].get_attribute("value"))
            return True
    except Exception:
        pass
    return False


def _pick_last_nonempty(sel) -> bool:
    try:
        options = sel.locator("option").all()
        non_empty = [o for o in options if o.get_attribute("value") not in ("", None)]
        if non_empty:
            sel.select_option(non_empty[-1].get_attribute("value"))
            return True
    except Exception:
        pass
    return False
