#!/usr/bin/env python3
"""
Autonomous job application CLI.

Usage:
    python apply.py --resume resume.pdf --role "Software Engineer"
    python apply.py --status
"""
import argparse
import json
import sys
from pathlib import Path


def load_json(path: str, label: str) -> dict | list:
    p = Path(path)
    if not p.exists():
        print(f"[error] {label} file not found: {path}")
        sys.exit(1)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"[error] Invalid JSON in {path}: {e}")
        sys.exit(1)


def merge_config_with_args(config: dict, args: argparse.Namespace) -> dict:
    if args.min_score is not None:
        config["application"]["min_match_score"] = args.min_score
    if args.headless:
        config["application"]["headed_browser"] = False
    return config


def run_pipeline(args: argparse.Namespace, config: dict, companies: list) -> None:
    from applicator.resume import parse_pdf
    from applicator.career_finder import find_career_page, UNSUPPORTED_ATS
    from applicator.scraper import get_listings
    from applicator.matcher import best_resume_for_job, print_match_summary
    from applicator.filler import BrowserSession
    from applicator.logger import log_application, get_applied_companies
    from applicator.utils import random_delay

    app_cfg = config.get("application", {})
    log_path = config.get("log_path", "applications.log")
    min_score = app_cfg.get("min_match_score", 0.65)
    max_apps = app_cfg.get("max_applications_per_run", 20)
    delay_range = app_cfg.get("delay_between_companies_s", [8, 20])

    print()
    resumes = []
    for path in args.resume:
        r = parse_pdf(path)
        resumes.append((path, r))
        print(f"[resume] {path}: {r.full_name or '(name not detected)'} | {len(r.skills)} skills")

    if not resumes:
        print("[error] No resumes loaded")
        return

    applied_companies = get_applied_companies(log_path) if args.skip_applied else set()

    total_applied = 0
    companies_to_process = companies[:args.limit] if args.limit else companies

    for company in companies_to_process:
            company_name = company["name"]

            if company_name in applied_companies:
                print(f"\n[skip] {company_name}: already applied")
                continue

            if total_applied >= max_apps:
                print(f"\n[limit] Reached max applications per run ({max_apps}). Stopping.")
                break

            print(f"\n{'='*60}")
            print(f"  Processing: {company_name}")
            print(f"{'='*60}")

            career_result = find_career_page(company)
            if not career_result:
                log_application(log_path, company_name, "", "", "unknown", "error", error="Career page not found")
                continue

            if career_result.ats_type in UNSUPPORTED_ATS:
                print(f"[skip] {company_name}: ATS '{career_result.ats_type}' not supported")
                log_application(log_path, company_name, "", career_result.url, career_result.ats_type, "error",
                                error=f"Unsupported ATS: {career_result.ats_type}")
                continue

            listings = get_listings(career_result, company_name, args.role, max_per_company=5)
            if not listings:
                print(f"[{company_name}] No listings found")
                continue

            print(f"[{company_name}] Found {len(listings)} listings. Scoring...")

            # Score all jobs first before opening browser
            scored = []
            for job in listings:
                print(f"  Scoring: {job.title}...")
                resume, resume_path, match = best_resume_for_job(job, resumes, args.role)
                print_match_summary(job, match)
                if match.score >= min_score:
                    scored.append((job, resume, resume_path, match))
                else:
                    print(f"  [skip] Score {match.score:.0%} below threshold {min_score:.0%}")
                    log_application(log_path, company_name, job.title, job.url,
                                    job.ats_type, "skipped_score", match.score)

            if not scored:
                random_delay(delay_range[0], delay_range[1])
                continue

            if args.dryrun:
                for job, resume, resume_path, match in scored:
                    log_application(log_path, company_name, job.title, job.url,
                                    job.ats_type, "dry_run", match.score)
                    print(f"  [dry-run] Would apply to: {job.title}")
                random_delay(delay_range[0], delay_range[1])
                continue

            # Fresh browser context per company — prevents one bot-detected tab
            # from killing all subsequent applications
            with BrowserSession(config) as browser_session:
              for job, resume, resume_path, match in scored:
                print(f"\n  Applying to: {job.title} @ {job.company}...")
                success, status = browser_session.apply(
                    job, resume, match,
                    resume_pdf_path=resume_path,
                    include_workday=args.include_workday,
                )

                if status == "skipped_captcha":
                    log_application(log_path, company_name, job.title, job.url,
                                    job.ats_type, "skipped_captcha", match.score, error="CAPTCHA, user skipped")
                elif success:
                    log_application(log_path, company_name, job.title, job.url,
                                    job.ats_type, "applied", match.score)
                    total_applied += 1
                    print(f"  [applied] {job.title} @ {company_name}")
                else:
                    log_application(log_path, company_name, job.title, job.url,
                                    job.ats_type, "error", match.score, error=status)

                if total_applied >= max_apps:
                    break

            random_delay(delay_range[0], delay_range[1])

    print(f"\n{'='*60}")
    print(f"  Done. Applied to {total_applied} positions.")
    print(f"  Log: {log_path}")
    print(f"{'='*60}\n")


def main():
    parser = argparse.ArgumentParser(
        description="Autonomous job application CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python apply.py --resume resume.pdf --role "Software Engineer"
  python apply.py --resume resume.pdf --role "ML Engineer" --dryrun --limit 3
  python apply.py --status
        """,
    )
    parser.add_argument("--resume", nargs="+", help="Path(s) to resume PDFs — best one is auto-selected per job")
    parser.add_argument("--role", help="Target role (e.g. 'Software Engineer')")
    parser.add_argument("--companies", default="companies.json", help="Path to companies JSON (default: companies.json)")
    parser.add_argument("--config", default="config.json", help="Path to config JSON (default: config.json)")
    parser.add_argument("--limit", type=int, default=None, help="Process only first N companies")
    parser.add_argument("--min-score", type=float, default=None, help="Override match score threshold (0.0-1.0)")
    parser.add_argument("--dryrun", action="store_true", help="Discover and score but do not submit applications")
    parser.add_argument("--headless", action="store_true", help="Run browser headlessly (default: headed)")
    parser.add_argument("--skip-applied", action="store_true", help="Skip companies already in applications.log")
    parser.add_argument("--include-workday", action="store_true", help="Include Workday portals (requires manual steps)")
    parser.add_argument("--status", action="store_true", help="Print applications.log summary and exit")

    args = parser.parse_args()

    config = load_json(args.config, "Config") if Path(args.config).exists() else {}

    if not config:
        print("[warning] No config.json found. Create one from config.example.json")
        config = {
            "applicant": {},
            "application": {
                "min_match_score": 0.65,
                "max_applications_per_run": 20,
                "delay_between_companies_s": [8, 20],
                "headed_browser": True,
                "chrome_profile_dir": "~/.job_applicator/chrome_profile",
            },
            "log_path": "applications.log",
        }

    log_path = config.get("log_path", "applications.log")

    if args.status:
        from applicator.logger import print_status_table
        print_status_table(log_path)
        return

    if not args.resume:
        args.resume = config.get("resumes", [])
    if not args.resume:
        parser.error("--resume is required (or set 'resumes' list in config.json)")
    if not args.role:
        parser.error("--role is required (unless using --status)")

    for r in args.resume:
        if not Path(r).exists():
            print(f"[error] Resume file not found: {r}")
            sys.exit(1)

    config = merge_config_with_args(config, args)

    companies = load_json(args.companies, "Companies")
    if not isinstance(companies, list) or not companies:
        print("[error] companies.json must be a non-empty JSON array")
        sys.exit(1)

    print(f"\nAutonomous Job Applicator")
    print(f"  Resumes  : {', '.join(args.resume)}")
    print(f"  Role     : {args.role}")
    print(f"  Companies: {len(companies)} loaded")
    print(f"  Mode     : {'DRY RUN' if args.dryrun else 'LIVE'}")
    print(f"  Threshold: {config['application'].get('min_match_score', 0.65):.0%} match score")

    run_pipeline(args, config, companies)


if __name__ == "__main__":
    main()
