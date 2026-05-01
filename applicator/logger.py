import json
from datetime import datetime, timezone
from pathlib import Path


def log_application(
    log_path: str,
    company: str,
    job_title: str,
    job_url: str,
    ats_type: str,
    status: str,
    match_score: float | None = None,
    error: str | None = None,
) -> None:
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "company": company,
        "job_title": job_title,
        "job_url": job_url,
        "ats_type": ats_type,
        "status": status,
        "match_score": round(match_score, 3) if match_score is not None else None,
        "error": error,
    }
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


def read_log(log_path: str) -> list[dict]:
    path = Path(log_path)
    if not path.exists():
        return []
    records = []
    with open(log_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return records


def print_status_table(log_path: str) -> None:
    records = read_log(log_path)
    if not records:
        print("No applications logged yet.")
        return

    counts: dict[str, int] = {}
    for r in records:
        counts[r["status"]] = counts.get(r["status"], 0) + 1

    print(f"\n{'='*70}")
    print(f"  Application Log: {log_path}  ({len(records)} total entries)")
    print(f"{'='*70}")
    print(f"  {'Status':<20} {'Count':>6}")
    print(f"  {'-'*28}")
    for status, count in sorted(counts.items()):
        print(f"  {status:<20} {count:>6}")
    print(f"{'='*70}")

    print(f"\n  {'Date':<22} {'Company':<18} {'Title':<28} {'Score':>5}  {'Status'}")
    print(f"  {'-'*90}")
    for r in records[-20:]:
        ts = r["timestamp"][:10]
        score = f"{r['match_score']:.2f}" if r["match_score"] is not None else "  —  "
        title = (r["job_title"] or "")[:27]
        company = (r["company"] or "")[:17]
        print(f"  {ts:<22} {company:<18} {title:<28} {score:>5}  {r['status']}")

    if len(records) > 20:
        print(f"  ... and {len(records) - 20} older entries")
    print()


def get_applied_companies(log_path: str) -> set[str]:
    return {r["company"] for r in read_log(log_path) if r["status"] == "applied"}
