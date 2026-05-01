import random
import time
from pathlib import Path

import httpx


CAPTCHA_SELECTORS = [
    "iframe[src*='hcaptcha.com']",
    "iframe[src*='recaptcha.net/recaptcha/api2/bframe']",
    "iframe[src*='challenges.cloudflare.com']",
    ".h-captcha iframe",
]


def random_delay(min_s: float = 1.0, max_s: float = 4.0) -> None:
    time.sleep(random.uniform(min_s, max_s))


def retry(fn, attempts: int = 3, backoff: float = 2.0):
    last_err = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as e:
            last_err = e
            if i < attempts - 1:
                time.sleep(backoff * (i + 1))
    raise last_err



def get_stealth_browser(playwright, config: dict):
    headed = config["application"].get("headed_browser", True)

    browser = playwright.chromium.launch(
        headless=not headed,
        args=[
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
        ],
    )

    context = browser.new_context(
        viewport={"width": 1280, "height": 800},
        locale="en-US",
        timezone_id="America/Los_Angeles",
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
    )

    return context


def new_stealth_page(context):
    page = context.new_page()
    try:
        from playwright_stealth import stealth_sync
        stealth_sync(page)
    except ImportError:
        pass
    return page


def check_for_captcha(page) -> bool:
    for selector in CAPTCHA_SELECTORS:
        el = page.query_selector(selector)
        if el and el.is_visible():
            return True
    return False


def prompt_captcha_solve(url: str) -> bool:
    print(f"\n[CAPTCHA] Detected at: {url}")
    print("Solve it in the browser window, then press Enter to continue (or type 'skip' to skip this application):")
    response = input().strip().lower()
    return response != "skip"



def httpx_client() -> httpx.Client:
    return httpx.Client(
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        },
        follow_redirects=True,
        timeout=15.0,
    )
