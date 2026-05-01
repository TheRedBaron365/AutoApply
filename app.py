import io
import os
import re
import sqlite3
from datetime import datetime

import pdfplumber
from dotenv import load_dotenv
from flask import Flask, Response, g, jsonify, redirect, render_template, request, stream_with_context, url_for
from groq import Groq
from pdfminer.pdfpage import PDFTextExtractionNotAllowed

load_dotenv()

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = int(os.getenv("MAX_PDF_SIZE_MB", 5)) * 1024 * 1024
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-key")

client = Groq(api_key=os.environ["GROQ_API_KEY"])

DB_PATH = os.path.join(os.path.dirname(__file__), "analyses.db")
RESUME_TEXT_LIMIT = 15_000

SYSTEM_PROMPT = """You are a brutally honest career advisor and technical hiring manager with 15 years of experience at top-tier tech companies. You do not sugarcoat, hedge, or give vague advice. Your job is to produce a concrete, actionable gap analysis between a candidate's resume and a job description.

Rules you MUST follow:
- Never say "consider learning X" — always say "learn X using [specific resource] for [specific hours/day] for [specific weeks]"
- Never say "strong background in Y" — say exactly what specific technologies, versions, and depth of experience the resume demonstrates
- Never give timeline estimates without justification — show your reasoning
- If the gap is too large (>6 months of full-time learning), say so explicitly with a "Hard Truths" section
- Specific resources only: name the exact course, book, documentation section, or project — not categories like "online courses" or "YouTube"
- Be specific about what "done" looks like at the end of each week — it must be a testable, observable outcome"""

OUTPUT_FORMAT = """Produce your analysis in EXACTLY this structure. Do not add sections. Do not skip sections.

# QUICK SNAPSHOT

- **Role:** [The job title exactly as stated in the JD]
- **Readiness:** [Exact phrase: "X weeks of focused learning away" — or "Ready to apply now" if no significant gaps]
- **Verdict:** [One direct sentence — what should this person do right now and why]
- **Top 3 Gaps:** [The three most critical missing skills, comma-separated]

---

# SKILLS AUDIT

## Skills You Have (that the JD requires)
List each skill with a 1-sentence honest assessment of your demonstrated depth. Format:
- [Skill]: [What the resume actually shows, e.g. "2 years of Django, no DRF mentioned, no async experience visible"]

## Skills You're Missing Entirely
List each required skill not mentioned anywhere in the resume. Be complete.
- [Skill]: [Why it matters for this specific role, one sentence]

## Partial Matches (you have related experience, not the exact thing)
- [What you have] → [What they want]: [The gap and why it matters]

# REALISTIC TIMELINE ASSESSMENT

State clearly: "You are [X] weeks/months of focused learning away from being a credible applicant."

Justify this by summing the time estimates in the learning plan below. If the total exceeds 3 months, say so and explain what to prioritize if the user wants to apply sooner.

# WEEK-BY-WEEK LEARNING PLAN

For each skill gap, provide a block in exactly this format:

## Week [N]-[M]: [Skill Name]
**Daily commitment:** [X hours/day]
**Resource:** [Exact resource name — e.g., "The official Kubernetes documentation interactive tutorial at kubernetes.io/docs/tutorials/kubernetes-basics/", or "FastAPI documentation at fastapi.tiangolo.com specifically the Tutorial - User Guide section", or "Andrej Karpathy's Neural Networks: Zero to Hero playlist on YouTube (12 hours total)"]
**What to build:** [A specific mini-project you will complete, not a vague "practice"]
**Done looks like:** [A specific, testable outcome — e.g., "You can deploy a 3-tier app to a local k8s cluster, expose it via a NodePort service, and roll back a bad deployment without looking at docs"]

# APPLICATION STRATEGY

**Apply now or wait?** [Direct answer with reasoning]

If applying now:
- **Honest framing for cover letter:** [2-3 sentences that acknowledge the gap without being weak — how to frame your adjacent experience]
- **Skills to emphasize most:** [Ranked list, most relevant first]
- **What to NOT mention** (things that will hurt more than help): [List]

If waiting:
- **Minimum viable milestone to apply:** [The specific point in the learning plan where you become a plausible candidate]

# HARD TRUTHS (only include this section if the gap exceeds 6 months OR the resume has fundamental structural problems)

If the gap is so large that applying within 3 months is unrealistic, OR if the resume has fundamental structural problems that will hurt regardless of skills, say so here. Be direct. Candidates deserve to know when they are wasting their time."""


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

def get_db() -> sqlite3.Connection:
    if "db" not in g:
        conn = sqlite3.connect(DB_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
        conn.row_factory = sqlite3.Row
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(e=None):
    db = g.pop("db", None)
    if db:
        db.close()


def init_db():
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS analyses (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT    NOT NULL,
                job_title  TEXT    NOT NULL,
                company    TEXT,
                analysis_text TEXT NOT NULL,
                readiness  TEXT
            )
        """)


_READINESS_RE = re.compile(
    r"(\d+)[–\-]?(\d+)?\s*(week|month)s?\s+of\s+focused",
    re.IGNORECASE,
)


def _extract_readiness(text: str) -> str | None:
    m = _READINESS_RE.search(text)
    if not m:
        if re.search(r"ready\s+to\s+apply\s+now", text, re.IGNORECASE):
            return "Ready now"
        return None
    lo, hi, unit = m.group(1), m.group(2), m.group(3)
    n = int(hi or lo)
    unit_plural = unit + ("s" if n != 1 else "")
    return f"{lo}–{hi} {unit_plural}" if hi else f"{lo} {unit_plural}"


def save_analysis(job_title: str, company: str | None, text: str) -> int:
    db = get_db()
    cur = db.execute(
        "INSERT INTO analyses (created_at, job_title, company, analysis_text, readiness) VALUES (?,?,?,?,?)",
        (
            datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
            job_title,
            company or None,
            text,
            _extract_readiness(text),
        ),
    )
    db.commit()
    return cur.lastrowid


# ---------------------------------------------------------------------------
# Template filters
# ---------------------------------------------------------------------------

@app.template_filter("readiness_class")
def readiness_class(r: str | None) -> str:
    if not r:
        return "neutral"
    low = r.lower()
    if "ready" in low:
        return "green"
    if "month" in low:
        return "red"
    m = re.search(r"\d+", low)
    if m:
        n = int(m.group())
        if n <= 4:
            return "green"
        if n <= 10:
            return "amber"
    return "red"


@app.template_filter("initials")
def initials(s: str | None) -> str:
    if not s:
        return "?"
    words = s.strip().split()
    return "".join(w[0].upper() for w in words[:2] if w)


@app.template_filter("fmt_date")
def fmt_date(s: str) -> str:
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").strftime("%b %d, %Y")
    except Exception:
        return s


@app.template_filter("fmt_datetime")
def fmt_datetime(s: str) -> str:
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").strftime("%b %d, %Y · %I:%M %p UTC")
    except Exception:
        return s


# ---------------------------------------------------------------------------
# Core analysis logic
# ---------------------------------------------------------------------------

def extract_pdf_text(file_bytes: bytes) -> str:
    text_parts = []
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        for page in pdf.pages:
            text = page.extract_text(x_tolerance=3, y_tolerance=3)
            if text:
                text_parts.append(text)
    return "\n\n".join(text_parts)


def build_prompt(resume_text: str, job_description: str) -> str:
    truncation_notice = ""
    if len(resume_text) > RESUME_TEXT_LIMIT:
        resume_text = resume_text[:RESUME_TEXT_LIMIT]
        truncation_notice = "\n\n[Note: Resume text was truncated to 15,000 characters for analysis.]\n"

    return f"""## RESUME TEXT
{resume_text}{truncation_notice}

## JOB DESCRIPTION
{job_description}

---

{OUTPUT_FORMAT}"""


def stream_analysis(resume_text: str, job_description: str):
    try:
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_prompt(resume_text, job_description)},
            ],
            max_tokens=8192,
            stream=True,
        )
        for chunk in response:
            text = chunk.choices[0].delta.content
            if text:
                yield text
    except Exception as e:
        err = str(e).lower()
        if "quota" in err or "rate" in err or "429" in err:
            yield "\n\n__ERROR__:Rate limit hit — wait a moment and try again."
        elif "api key" in err or "invalid" in err or "permission" in err:
            yield "\n\n__ERROR__:Invalid or missing Groq API key. Check your .env file."
        else:
            yield f"\n\n__ERROR__:Unexpected error: {str(e)}"


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def dashboard():
    rows = get_db().execute(
        "SELECT id, created_at, job_title, company, readiness FROM analyses ORDER BY created_at DESC"
    ).fetchall()
    return render_template("dashboard.html", analyses=[dict(r) for r in rows])


@app.route("/new")
def new_analysis():
    return render_template("new.html")


@app.route("/analysis/<int:analysis_id>")
def view_analysis(analysis_id: int):
    row = get_db().execute("SELECT * FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
    if not row:
        return redirect(url_for("dashboard"))
    return render_template("analysis.html", analysis=dict(row))


@app.route("/analysis/<int:analysis_id>", methods=["DELETE"])
def delete_analysis(analysis_id: int):
    db = get_db()
    db.execute("DELETE FROM analyses WHERE id = ?", (analysis_id,))
    db.commit()
    return jsonify({"ok": True})


@app.route("/analyze", methods=["POST"])
def analyze():
    pdf_file = request.files.get("pdf_file")
    resume_text_input = request.form.get("resume_text", "").strip()
    job_description = request.form.get("job_description", "").strip()
    job_title = request.form.get("job_title", "").strip() or "Untitled Role"
    company = request.form.get("company", "").strip() or None

    if not job_description:
        return jsonify({"error": "Job description is required."}), 400
    if len(job_description) > 10_000:
        return jsonify({"error": "Job description is too long (max 10,000 characters)."}), 400

    resume_text = ""
    if pdf_file and pdf_file.filename:
        file_bytes = pdf_file.read()
        if file_bytes[:4] != b"%PDF":
            return jsonify({"error": "Uploaded file does not appear to be a valid PDF."}), 400
        try:
            resume_text = extract_pdf_text(file_bytes)
        except PDFTextExtractionNotAllowed:
            return jsonify({"error": "PDF is password-protected. Remove the password and try again."}), 400
        except Exception:
            return jsonify({"error": "Could not read the PDF. Try a different file or paste your resume text."}), 400
        if not resume_text.strip():
            return jsonify({"error": "Could not extract text from this PDF (possibly a scanned image). Paste your resume text instead."}), 400
    elif resume_text_input:
        resume_text = resume_text_input
    else:
        return jsonify({"error": "Please upload a resume PDF or paste your resume text."}), 400

    def generate():
        chunks: list[str] = []
        error_occurred = False
        for chunk in stream_analysis(resume_text, job_description):
            chunks.append(chunk)
            yield chunk
            if "__ERROR__" in chunk:
                error_occurred = True
                break

        if not error_occurred:
            full_text = "".join(chunks)
            try:
                analysis_id = save_analysis(job_title, company, full_text)
                yield f"\n\n__SAVED__:{analysis_id}"
            except Exception as exc:
                yield f"\n\n__ERROR__:Failed to save: {exc}"

    return Response(stream_with_context(generate()), mimetype="text/plain")


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


init_db()

if __name__ == "__main__":
    app.run(debug=True)
