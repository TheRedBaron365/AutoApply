import io
import json
import os
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

import pdfplumber


SKILLS_VOCAB = {
    # Languages
    "python", "java", "c++", "c#", "javascript", "typescript", "go", "golang",
    "rust", "scala", "kotlin", "swift", "ruby", "r", "matlab", "julia", "c",
    "bash", "shell", "perl", "php", "dart", "elixir", "erlang", "ocaml",
    # ML / AI
    "machine learning", "deep learning", "neural network", "pytorch", "tensorflow",
    "keras", "scikit-learn", "sklearn", "transformers", "llm", "nlp",
    "natural language processing", "computer vision", "reinforcement learning",
    "supervised learning", "unsupervised learning", "cnn", "rnn", "lstm",
    "transformer", "bert", "gpt", "diffusion", "gan", "vae", "rag",
    "fine-tuning", "finetuning", "inference", "training", "cuda", "triton",
    # Systems / Infra
    "linux", "unix", "docker", "kubernetes", "k8s", "aws", "gcp", "azure",
    "terraform", "ansible", "ci/cd", "devops", "git", "github", "gitlab",
    "microservices", "distributed systems", "hpc", "gpu programming",
    "fpga", "vhdl", "verilog", "embedded systems", "real-time", "rtos",
    "systems programming", "multithreading", "concurrency",
    # Data
    "sql", "postgresql", "mysql", "mongodb", "redis", "elasticsearch",
    "kafka", "spark", "hadoop", "airflow", "dbt", "data pipeline", "etl",
    "data engineering", "data science", "pandas", "numpy", "scipy",
    # Robotics / Autonomy
    "ros", "ros2", "slam", "path planning", "motion planning", "control systems",
    "pid", "kalman filter", "sensor fusion", "lidar", "radar",
    "autonomous", "autonomy", "robotics", "localization", "mapping",
    "computer vision", "opencv", "point cloud", "3d perception",
    # Quant / Finance
    "quantitative", "trading", "financial modeling", "risk management",
    "statistics", "probability", "stochastic", "monte carlo", "derivatives",
    "algorithmic trading", "market making", "time series",
    # Defense / Security
    "security clearance", "top secret", "ts/sci", "dod", "nist",
    "cybersecurity", "reverse engineering", "penetration testing", "cryptography",
    # Software engineering
    "api", "rest", "graphql", "grpc", "system design", "software architecture",
    "agile", "scrum", "tdd", "testing", "unit testing", "integration testing",
    "object-oriented", "functional programming", "design patterns",
    # Hardware / Chip
    "asic", "rtl", "synthesis", "place and route", "signoff", "dv",
    "design verification", "uvm", "systemverilog", "analog", "mixed-signal",
    "vlsi", "cmos", "silicon", "chip design", "hardware design",
    # Bio / Pharma
    "bioinformatics", "genomics", "proteomics", "drug discovery", "clinical",
    "laboratory", "wet lab", "sequencing", "computational biology",
    # Space / Aerospace
    "flight software", "avionics", "gnc", "guidance navigation control",
    "orbital mechanics", "spacecraft", "propulsion", "launch vehicle",
    "mission planning", "faa", "do-178",
}


@dataclass
class ResumeData:
    first_name: str = ""
    last_name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    linkedin_url: str = ""
    github_url: str = ""
    portfolio_url: str = ""
    skills: list[str] = field(default_factory=list)
    experience_summary: str = ""
    education: list[str] = field(default_factory=list)
    raw_text: str = ""

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()


def _extract_pdf_text(path: str) -> str:
    text_parts = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            text = page.extract_text(x_tolerance=3, y_tolerance=3)
            if text:
                text_parts.append(text)
    return "\n\n".join(text_parts)


def _extract_email(text: str) -> str:
    m = re.search(r"[\w.+\-]+@[\w\-]+\.[a-zA-Z]{2,}", text)
    return m.group() if m else ""


def _extract_phone(text: str) -> str:
    m = re.search(r"\+?1?[\s.\-]?\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}", text)
    return m.group().strip() if m else ""


def _extract_linkedin(text: str) -> str:
    m = re.search(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[\w\-]+/?", text, re.IGNORECASE)
    return m.group() if m else ""


def _extract_github(text: str) -> str:
    m = re.search(r"(?:https?://)?(?:www\.)?github\.com/[\w\-]+/?", text, re.IGNORECASE)
    url = m.group() if m else ""
    if not url.startswith("http") and url:
        url = "https://" + url
    return url


def _extract_name(text: str) -> tuple[str, str]:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for line in lines[:8]:
        if re.match(r"^[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3}$", line):
            parts = line.split()
            return parts[0], " ".join(parts[1:])
    return "", ""


def _extract_skills(text: str) -> list[str]:
    text_lower = text.lower()
    found = []
    for skill in sorted(SKILLS_VOCAB):
        if re.search(r"\b" + re.escape(skill) + r"\b", text_lower):
            found.append(skill)
    return found


def _extract_experience_summary(text: str) -> str:
    lines = text.splitlines()
    title_keywords = {
        "engineer", "developer", "scientist", "analyst", "architect",
        "manager", "lead", "director", "intern", "researcher", "consultant",
    }
    titles = []
    years_matches = re.findall(r"(\d{4})\s*[-–]\s*(present|\d{4})", text, re.IGNORECASE)

    for line in lines:
        lower = line.lower()
        if any(kw in lower for kw in title_keywords) and len(line) < 80:
            titles.append(line.strip())
        if len(titles) >= 4:
            break

    years_exp = None
    m = re.search(r"(\d+)\+?\s+years?\s+(?:of\s+)?(?:experience|exp)", text, re.IGNORECASE)
    if m:
        years_exp = m.group()

    parts = []
    if titles:
        parts.append(f"Roles: {'; '.join(titles[:3])}")
    if years_matches:
        parts.append(f"Date ranges found: {len(years_matches)}")
    if years_exp:
        parts.append(years_exp)

    return ". ".join(parts) if parts else "See resume for details."


def _extract_education(text: str) -> list[str]:
    edu_keywords = ["bachelor", "master", "phd", "b.s.", "m.s.", "b.e.", "m.e.",
                    "university", "college", "institute", "school of"]
    lines = text.splitlines()
    found = []
    for line in lines:
        if any(kw in line.lower() for kw in edu_keywords) and len(line) < 120:
            found.append(line.strip())
        if len(found) >= 4:
            break
    return found


def parse_pdf(path: str, **kwargs) -> ResumeData:
    pdf_path = Path(path)
    cache_path = pdf_path.with_suffix(".parsed.json")
    pdf_mtime = pdf_path.stat().st_mtime

    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if cached.get("_mtime") == pdf_mtime:
                cached.pop("_mtime", None)
                data = ResumeData(**{k: v for k, v in cached.items() if k in ResumeData.__dataclass_fields__})
                print(f"[resume] Loaded cached parse from {cache_path.name}")
                return data
        except Exception:
            pass

    print(f"[resume] Parsing {pdf_path.name}...")
    raw_text = _extract_pdf_text(path)

    first_name, last_name = _extract_name(raw_text)

    data = ResumeData(
        first_name=first_name,
        last_name=last_name,
        email=_extract_email(raw_text),
        phone=_extract_phone(raw_text),
        linkedin_url=_extract_linkedin(raw_text),
        github_url=_extract_github(raw_text),
        skills=_extract_skills(raw_text),
        experience_summary=_extract_experience_summary(raw_text),
        education=_extract_education(raw_text),
        raw_text=raw_text,
    )

    print(f"[resume] Found {len(data.skills)} skills: {', '.join(data.skills[:8])}{'...' if len(data.skills) > 8 else ''}")

    cache_data = asdict(data)
    cache_data["_mtime"] = pdf_mtime
    cache_path.write_text(json.dumps(cache_data, indent=2), encoding="utf-8")

    return data
