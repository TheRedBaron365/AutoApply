import re
from dataclasses import dataclass

import httpx
from bs4 import BeautifulSoup

from .utils import httpx_client


ATS_PATTERNS = [
    (re.compile(r"boards\.greenhouse\.io|greenhouse\.io/jobs"), "greenhouse"),
    (re.compile(r"jobs\.lever\.co"), "lever"),
    (re.compile(r"\.myworkdayjobs\.com|wd\d+\.myworkdayjobs\.com"), "workday"),
    (re.compile(r"icims\.com"), "icims"),
    (re.compile(r"taleo\.net"), "taleo"),
    (re.compile(r"smartrecruiters\.com"), "smartrecruiters"),
    (re.compile(r"ashbyhq\.com"), "ashby"),
]

UNSUPPORTED_ATS = {"icims", "taleo"}

JOB_SIGNALS = ["open roles", "open positions", "job openings", "we're hiring",
               "careers", "apply now", "view openings", "join our team"]


@dataclass
class CareerPageResult:
    url: str
    ats_type: str
    confidence: str
    company_token: str = ""


def detect_ats_from_url(url: str) -> str:
    url_lower = url.lower()
    for pattern, ats_name in ATS_PATTERNS:
        if pattern.search(url_lower):
            return ats_name
    return "generic"


def _extract_company_token(url: str, ats_type: str) -> str:
    if ats_type == "greenhouse":
        m = re.search(r"boards\.greenhouse\.io/([^/?#]+)", url)
        if m:
            return m.group(1)
        m = re.search(r"greenhouse\.io/([^/?#]+)", url)
        if m:
            return m.group(1)
    elif ats_type == "lever":
        m = re.search(r"jobs\.lever\.co/([^/?#]+)", url)
        if m:
            return m.group(1)
    return ""


def _has_job_signals(html: str) -> bool:
    text = html.lower()
    return any(signal in text for signal in JOB_SIGNALS)


def _probe_url(client: httpx.Client, url: str) -> CareerPageResult | None:
    if not url.startswith("http"):
        url = "https://" + url
    try:
        resp = client.head(url, timeout=8)
        if resp.status_code not in (200, 301, 302, 303, 307, 308):
            return None
        final_url = str(resp.url)
        ats = detect_ats_from_url(final_url)
        if ats != "generic":
            token = _extract_company_token(final_url, ats)
            return CareerPageResult(final_url, ats, "high", token)
        resp2 = client.get(final_url, timeout=10)
        if resp2.status_code == 200 and _has_job_signals(resp2.text):
            final_url2 = str(resp2.url)
            ats2 = detect_ats_from_url(final_url2)
            token = _extract_company_token(final_url2, ats2)
            return CareerPageResult(final_url2, ats2, "medium", token)
    except Exception:
        pass
    return None


def _search_duckduckgo(client: httpx.Client, company_name: str, domain: str) -> CareerPageResult | None:
    query = f"{company_name} careers jobs apply site:{domain}"
    try:
        resp = client.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            headers={"Accept": "text/html"},
            timeout=10,
        )
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.select("a.result__url, .result__a")[:8]:
            href = a.get("href", "")
            if not href.startswith("http"):
                continue
            ats = detect_ats_from_url(href)
            if ats != "generic":
                token = _extract_company_token(href, ats)
                return CareerPageResult(href, ats, "medium", token)
    except Exception:
        pass
    return None


def find_career_page(company: dict) -> CareerPageResult | None:
    name = company["name"]
    domain = company.get("domain", "")
    careers_url = company.get("careers_url")
    known_ats = company.get("ats")

    if careers_url:
        ats = known_ats or detect_ats_from_url(careers_url)
        token = company.get("token") or _extract_company_token(careers_url, ats)
        if not token:
            token = domain.split(".")[0].lower()
        return CareerPageResult(careers_url, ats, "high", token)

    client = httpx_client()

    candidates = []
    if domain:
        candidates = [
            f"https://{domain}/careers",
            f"https://{domain}/jobs",
            f"https://careers.{domain}",
            f"https://jobs.{domain}",
            f"https://{domain}/about/careers",
            f"https://{domain}/work-with-us",
        ]

    for url in candidates:
        result = _probe_url(client, url)
        if result:
            print(f"[career_finder] {name}: found via direct probe → {result.ats_type} ({result.url[:60]})")
            return result

    if domain:
        result = _search_duckduckgo(client, name, domain)
        if result:
            print(f"[career_finder] {name}: found via DuckDuckGo → {result.ats_type} ({result.url[:60]})")
            return result

    print(f"[career_finder] {name}: could not find career page")
    return None
