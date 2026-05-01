import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


ACCOUNTS_FILE = Path.home() / ".job_applicator" / "accounts.json"


def _load_accounts() -> dict:
    if ACCOUNTS_FILE.exists():
        try:
            return json.loads(ACCOUNTS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_accounts(accounts: dict) -> None:
    ACCOUNTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    ACCOUNTS_FILE.write_text(json.dumps(accounts, indent=2), encoding="utf-8")


def _derive_password(base_password: str, domain: str) -> str:
    suffix = hashlib.sha256(f"{base_password}:{domain}".encode()).hexdigest()[:6].upper()
    return f"{base_password}{suffix}!"


def ensure_account(domain: str, config: dict) -> dict:
    accounts = _load_accounts()
    if domain in accounts:
        return accounts[domain]

    applicant = config["applicant"]
    email = applicant["email"]
    base_pw = applicant.get("account_base_password", "JobApply2026")
    password = _derive_password(base_pw, domain)

    creds = {
        "email": email,
        "password": password,
        "domain": domain,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "pending",
    }

    accounts[domain] = creds
    _save_accounts(accounts)
    return creds


def mark_account_verified(domain: str) -> None:
    accounts = _load_accounts()
    if domain in accounts:
        accounts[domain]["status"] = "verified"
        _save_accounts(accounts)


def _poll_gmail_for_verification(email: str, app_password: str, domain: str, timeout_s: int = 120) -> str | None:
    import imaplib
    import time
    import email as email_lib
    import re

    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with imaplib.IMAP4_SSL("imap.gmail.com") as mail:
                mail.login(email, app_password)
                mail.select("INBOX")
                _, msgs = mail.search(None, "UNSEEN")
                for num in reversed(msgs[0].split()):
                    _, data = mail.fetch(num, "(RFC822)")
                    msg = email_lib.message_from_bytes(data[0][1])
                    body = ""
                    if msg.is_multipart():
                        for part in msg.walk():
                            if part.get_content_type() == "text/plain":
                                body = part.get_payload(decode=True).decode("utf-8", errors="ignore")
                                break
                    else:
                        body = msg.get_payload(decode=True).decode("utf-8", errors="ignore")
                    urls = re.findall(r"https?://[^\s<>\"']+", body)
                    for url in urls:
                        if "verif" in url.lower() or "confirm" in url.lower() or domain in url.lower():
                            return url
        except Exception:
            pass
        time.sleep(5)
    return None
