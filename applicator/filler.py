from playwright.sync_api import sync_playwright

from .resume import ResumeData
from .scraper import JobListing
from .matcher import MatchResult
from .utils import get_stealth_browser, new_stealth_page, random_delay
from .ats import greenhouse, lever, generic


def apply_to_job(
    job: JobListing,
    resume: ResumeData,
    match: MatchResult,
    config: dict,
    resume_pdf_path: str,
    include_workday: bool = False,
    _shared_context=None,
) -> tuple[bool, str]:
    ats = job.ats_type

    def _run(context):
        page = new_stealth_page(context)
        try:
            if ats == "greenhouse":
                success = greenhouse.apply(page, job, resume, match, config, resume_pdf_path)
            elif ats == "lever":
                success = lever.apply(page, job, resume, match, config, resume_pdf_path)
            elif ats == "workday":
                if not include_workday:
                    print(f"[filler] Skipping Workday portal (pass --include-workday to enable)")
                    return False, "skipped_workday"
                from .ats import workday
                success = workday.apply(page, job, resume, match, config, resume_pdf_path)
            else:
                ollama_cfg = config.get("ollama", {})
                success = generic.apply(
                    page, job, resume, match, config, resume_pdf_path,
                    ollama_base_url=ollama_cfg.get("base_url", "http://localhost:11434"),
                    model=ollama_cfg.get("match_model", "llama3.2"),
                )
            return success, "applied" if success else "error"
        except Exception as e:
            msg = str(e)
            if "closed" in msg.lower():
                print(f"[filler] Browser page closed — bot detection likely. Skipping.")
                return False, "error: bot_detected"
            print(f"[filler] Unexpected error: {e}")
            return False, f"error: {e}"
        finally:
            try:
                page.close()
            except Exception:
                pass

    if _shared_context is not None:
        return _run(_shared_context)

    with sync_playwright() as p:
        context = get_stealth_browser(p, config)
        browser = context.browser
        try:
            return _run(context)
        finally:
            try:
                context.close()
            except Exception:
                pass
            try:
                browser.close()
            except Exception:
                pass


class BrowserSession:
    def __init__(self, config: dict):
        self._config = config
        self._playwright = None
        self._browser = None
        self._context = None

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self._playwright = sync_playwright().start()
        self._context = get_stealth_browser(self._playwright, self._config)
        self._browser = self._context.browser
        return self

    def __exit__(self, *args):
        if self._context:
            try:
                self._context.close()
            except Exception:
                pass
        if self._browser:
            try:
                self._browser.close()
            except Exception:
                pass
        if self._playwright:
            self._playwright.stop()

    def apply(self, job, resume, match, resume_pdf_path, include_workday=False):
        return apply_to_job(
            job, resume, match, self._config, resume_pdf_path,
            include_workday=include_workday,
            _shared_context=self._context,
        )
