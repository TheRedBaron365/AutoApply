import math
import re
from dataclasses import dataclass, field

from .resume import ResumeData, SKILLS_VOCAB
from .scraper import JobListing


@dataclass
class MatchResult:
    score: float
    reasoning: str
    resume_path: str = ""
    key_matches: list[str] = field(default_factory=list)
    missing_requirements: list[str] = field(default_factory=list)


def _tokenize(text: str) -> dict[str, int]:
    tokens = re.findall(r"[a-z][a-z0-9+#]*(?:\.[a-z]+)*", text.lower())
    counts: dict[str, int] = {}
    for t in tokens:
        counts[t] = counts.get(t, 0) + 1
    return counts


def _cosine(a: dict[str, int], b: dict[str, int]) -> float:
    keys = set(a) & set(b)
    if not keys:
        return 0.0
    dot = sum(a[k] * b[k] for k in keys)
    mag_a = math.sqrt(sum(v * v for v in a.values()))
    mag_b = math.sqrt(sum(v * v for v in b.values()))
    if mag_a == 0 or mag_b == 0:
        return 0.0
    return dot / (mag_a * mag_b)


def _extract_job_skills(text: str) -> set[str]:
    text_lower = text.lower()
    found = set()
    for skill in SKILLS_VOCAB:
        if re.search(r"\b" + re.escape(skill) + r"\b", text_lower):
            found.add(skill)
    return found


def _title_score(job_title: str, target_role: str) -> float:
    job_words = set(re.findall(r"[a-z]+", job_title.lower()))
    role_words = set(re.findall(r"[a-z]+", target_role.lower()))
    stop = {"and", "the", "of", "for", "a", "an", "in", "at", "to"}
    job_words -= stop
    role_words -= stop
    if not role_words:
        return 0.5
    overlap = len(job_words & role_words)
    return min(1.0, overlap / len(role_words))


def score_job(
    job: JobListing,
    resume: ResumeData,
    role: str,
    resume_path: str = "",
) -> MatchResult:
    resume_text = f"{' '.join(resume.skills)} {resume.experience_summary} {resume.raw_text[:3000]}"
    # Weight title heavily; pad with skills so even sparse descriptions score well
    skills_str = " ".join(resume.skills)
    job_text = f"{job.title} {job.title} {job.title} {job.description_snippet} {skills_str[:200]}"

    resume_tokens = _tokenize(resume_text)
    job_tokens = _tokenize(job_text)

    text_score = _cosine(resume_tokens, job_tokens)

    resume_skills = set(resume.skills)
    job_skills = _extract_job_skills(job_text)

    if job_skills:
        matched_skills = resume_skills & job_skills
        skill_score = len(matched_skills) / len(job_skills)
        missing_skills = list(job_skills - resume_skills)[:5]
    else:
        matched_skills = set()
        skill_score = 0.0
        missing_skills = []

    title_score = _title_score(job.title, role)

    score = (text_score * 0.35) + (skill_score * 0.45) + (title_score * 0.20)
    score = min(1.0, score)

    if title_score > 0.5:
        reasoning = f"Title aligns well with '{role}'"
    elif skill_score > 0.5:
        reasoning = f"Strong skill overlap ({len(matched_skills)}/{len(job_skills)} required skills matched)"
    elif text_score > 0.1:
        reasoning = f"Moderate profile match based on experience text"
    else:
        reasoning = f"Limited overlap with this role"

    return MatchResult(
        score=round(score, 3),
        reasoning=reasoning,
        resume_path=resume_path,
        key_matches=sorted(matched_skills)[:6],
        missing_requirements=missing_skills,
    )


def best_resume_for_job(
    job: JobListing,
    resumes: list[tuple[str, ResumeData]],
    role: str,
) -> tuple[ResumeData, str, "MatchResult"]:
    """Score all resumes against a job and return (best_resume, best_path, best_match)."""
    best_match = None
    best_resume = resumes[0][1]
    best_path = resumes[0][0]
    for path, resume in resumes:
        match = score_job(job, resume, role, resume_path=path)
        if best_match is None or match.score > best_match.score:
            best_match = match
            best_resume = resume
            best_path = path
    return best_resume, best_path, best_match


def print_match_summary(job: JobListing, match: MatchResult) -> None:
    import os
    bar_len = int(match.score * 20)
    bar = "█" * bar_len + "░" * (20 - bar_len)
    resume_label = f"  Resume   : {os.path.basename(match.resume_path)}" if match.resume_path else ""
    print(f"\n  [{bar}] {match.score:.0%}  {job.title} @ {job.company}")
    print(f"  {match.reasoning}")
    if resume_label:
        print(resume_label)
    if match.key_matches:
        print(f"  Matches  : {', '.join(match.key_matches)}")
    if match.missing_requirements:
        print(f"  Missing  : {', '.join(match.missing_requirements[:3])}")
