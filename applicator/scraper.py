import re
from dataclasses import dataclass

import httpx

from .career_finder import CareerPageResult
from .utils import httpx_client


# Title words that indicate a technical/engineering role worth considering
ENGINEERING_KEYWORDS = {
    "engineer", "engineering", "developer", "software", "infrastructure",
    "backend", "frontend", "fullstack", "full-stack", "platform", "systems",
    "ml", "ai", "data", "machine", "learning", "research", "scientist",
    "devops", "sre", "reliability", "security", "architect", "architecture",
    "embedded", "firmware", "hardware", "robotics", "autonomy", "perception",
    "simulation", "compiler", "runtime", "kernel", "distributed", "cloud",
    "gpu", "inference", "training", "algorithms", "technical", "quantitative",
    "quant", "hpc", "chip", "silicon", "vlsi", "asic", "fpga", "networking",
    "protocol", "cryptography", "quantum", "physics", "computational",
}

# Title words that immediately disqualify a role
EXCLUDE_KEYWORDS = {
    "account executive", "account manager", "sales", "marketing", "recruiter",
    "recruiting", "hr ", "human resources", "legal", "counsel", "attorney",
    "finance", "accounting", "controller", "cfo", "cmo", "cro",
    "content writer", "copywriter", "graphic designer", "social media",
    "customer success", "customer support", "office manager", "executive assistant",
    "business development", "partnerships", "growth", "communications",
    "public relations", "pr ", "brand",
}


@dataclass
class JobListing:
    title: str
    url: str
    company: str
    location: str
    description_snippet: str
    ats_type: str
    job_id: str = ""


def _is_relevant_title(title: str, role: str) -> bool:
    title_lower = title.lower()
    # Hard exclude non-technical roles
    if any(excl in title_lower for excl in EXCLUDE_KEYWORDS):
        return False
    role_words = set(re.findall(r"[a-z]+", role.lower()))
    title_words = set(re.findall(r"[a-z]+", title_lower))
    # Accept if title shares a word with the target role
    if role_words & title_words:
        return True
    # Accept if title contains any engineering keyword
    if title_words & ENGINEERING_KEYWORDS:
        return True
    return False


def _title_relevance(title: str, role: str) -> int:
    role_words = set(re.findall(r"[a-z]+", role.lower()))
    title_words = set(re.findall(r"[a-z]+", title.lower()))
    # Boost for exact role word matches, plus engineering keyword presence
    role_overlap = len(role_words & title_words)
    eng_overlap = len(title_words & ENGINEERING_KEYWORDS)
    return role_overlap * 3 + eng_overlap


def _dedup(listings: list[JobListing]) -> list[JobListing]:
    seen = set()
    result = []
    for job in listings:
        key = job.url or job.job_id or job.title
        if key not in seen:
            seen.add(key)
            result.append(job)
    return result


def _fetch_greenhouse(token: str, company_name: str, role: str, max_listings: int) -> list[JobListing]:
    client = httpx_client()
    try:
        resp = client.get(
            f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs",
            params={"content": "true"},
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"[scraper] Greenhouse API error for {token}: {e}")
        return []

    listings = []
    for job in data.get("jobs", []):
        title = job.get("title", "")
        if not _is_relevant_title(title, role):
            continue
        url = job.get("absolute_url", "")
        location = job.get("location", {}).get("name", "")
        snippet = ""
        if "content" in job:
            raw = re.sub(r"<[^>]+>", " ", job["content"])
            raw = re.sub(r"\s+", " ", raw).strip()
            snippet = raw[:600]
        listings.append(JobListing(
            title=title,
            url=url,
            company=company_name,
            location=location,
            description_snippet=snippet,
            ats_type="greenhouse",
            job_id=str(job.get("id", "")),
        ))

    listings = _dedup(listings)
    listings.sort(key=lambda j: _title_relevance(j.title, role), reverse=True)
    return listings[:max_listings]


def _fetch_lever(token: str, company_name: str, role: str, max_listings: int) -> list[JobListing]:
    client = httpx_client()
    try:
        resp = client.get(
            f"https://jobs.lever.co/{token}",
            params={"format": "json"},
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, list):
            raise ValueError("Unexpected response format")
    except Exception as e:
        print(f"[scraper] Lever API error for {token}: {e}")
        return []

    listings = []
    for job in data:
        title = job.get("text", "")
        if not _is_relevant_title(title, role):
            continue
        url = job.get("hostedUrl", "")
        location = job.get("categories", {}).get("location", "")
        snippet = job.get("descriptionPlain", "")[:400] if job.get("descriptionPlain") else ""
        listings.append(JobListing(
            title=title,
            url=url,
            company=company_name,
            location=location,
            description_snippet=snippet,
            ats_type="lever",
            job_id=job.get("id", ""),
        ))

    listings = _dedup(listings)
    listings.sort(key=lambda j: _title_relevance(j.title, role), reverse=True)
    return listings[:max_listings]


def _fetch_ashby(token: str, company_name: str, role: str, max_listings: int) -> list[JobListing]:
    client = httpx_client()
    try:
        resp = client.post(
            "https://api.ashbyhq.com/posting-api/job-board",
            json={"organizationHostedJobsPageName": token},
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"[scraper] Ashby API error for {token}: {e}")
        return []

    listings = []
    for job in data.get("jobPostings", []):
        title = job.get("title", "")
        if not _is_relevant_title(title, role):
            continue
        url = job.get("jobPostingPath", "")
        if url and not url.startswith("http"):
            url = f"https://jobs.ashbyhq.com/{token}/{job.get('id', '')}"
        location = job.get("locationName", "")
        snippet = job.get("descriptionPlain", "")[:400] if job.get("descriptionPlain") else ""
        listings.append(JobListing(
            title=title,
            url=url,
            company=company_name,
            location=location,
            description_snippet=snippet,
            ats_type="ashby",
            job_id=job.get("id", ""),
        ))

    listings = _dedup(listings)
    listings.sort(key=lambda j: _title_relevance(j.title, role), reverse=True)
    return listings[:max_listings]


def get_listings(result: CareerPageResult, company_name: str, role: str, max_per_company: int = 5) -> list[JobListing]:
    ats = result.ats_type
    token = result.company_token or company_name.lower().replace(" ", "")

    print(f"[scraper] {company_name}: fetching listings ({ats}, token={token})")

    if ats == "greenhouse":
        return _fetch_greenhouse(token, company_name, role, max_per_company)
    elif ats == "lever":
        return _fetch_lever(token, company_name, role, max_per_company)
    elif ats == "ashby":
        return _fetch_ashby(token, company_name, role, max_per_company)
    else:
        print(f"[scraper] {company_name}: ATS '{ats}' not yet fully supported for listing fetch")
        return []
