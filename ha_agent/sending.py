"""Step 8 - Email sending (Gmail SMTP, plain text).

TEST MODE IS THE DEFAULT: every email goes to TEST_EMAIL. Real businesses
are emailed only with live=True (--live) AND LIVE_SENDING_ENABLED=true in
.env. Daily cap, random delays, duplicate log, unsubscribe line, no links.
"""

import imaplib
import random
import smtplib
import ssl
import time
import datetime as dt
import email.utils
from email.message import EmailMessage

from .config import DATA, env, env_int, is_live_allowed
from . import utils as u

SEND_LOG = DATA / "send_log.json"


def smtp_connect():
    user, pw = env("SMTP_USER"), env("SMTP_PASS")
    if not user or not pw:
        raise RuntimeError("SMTP_USER / SMTP_PASS missing in .env")
    host, port = env("SMTP_HOST", "smtp.gmail.com"), env_int("SMTP_PORT", 465)
    ctx = ssl.create_default_context()
    if port == 465:
        s = smtplib.SMTP_SSL(host, port, context=ctx, timeout=60)
    else:
        s = smtplib.SMTP(host, port, timeout=60)
        s.starttls(context=ctx)
    s.login(user, pw)
    return s


def check_login():
    with smtp_connect():
        pass
    im = imaplib.IMAP4_SSL(env("IMAP_HOST", "imap.gmail.com"), timeout=60)
    im.login(env("SMTP_USER"), env("SMTP_PASS"))
    im.logout()
    return "Gmail SMTP + IMAP login OK (nothing sent)"


def send_mail(to, subject, body, in_reply_to=None):
    user = env("SMTP_USER")
    msg = EmailMessage()
    msg["From"] = f"{env('SENDER_NAME', user)} <{user}>"
    msg["To"] = to
    msg["Subject"] = subject
    msg_id = email.utils.make_msgid(domain=user.split("@")[-1])
    msg["Message-ID"] = msg_id
    if in_reply_to:
        msg["In-Reply-To"] = msg["References"] = in_reply_to
    msg.set_content(f"{body}\n\n{env('SENDER_NAME')}\n{env('SENDER_TITLE')}\n\n"
                    "If this isn't relevant, reply 'stop' and I won't email again.")
    with smtp_connect() as s:
        s.send_message(msg)
    return msg_id


def sent_today(log):
    today = dt.date.today().isoformat()
    return sum(1 for r in log.values() for t in r.get("times", [r.get("last", "")])
               if str(t).startswith(today))


def send_one(run_path, lead_id, live=False):
    if live and not is_live_allowed():
        raise RuntimeError("Live sending is off. Set LIVE_SENDING_ENABLED=true in .env to email real businesses.")
    companies = {c["lead_id"]: c for c in u.load(run_path / "companies.json", [])}
    log = u.load(SEND_LOG, {})
    c = companies.get(lead_id)
    if not c:
        raise ValueError("Lead not found in this run.")
    if lead_id in log:
        raise RuntimeError(f"Already emailed on {log[lead_id]['first'][:16]} - not sending twice.")
    m = c.get("messages") or {}
    if not m.get("email"):
        raise RuntimeError("No email draft for this lead.")
    if sent_today(log) >= env_int("DAILY_EMAIL_CAP", 25):
        raise RuntimeError("Daily email cap reached - try tomorrow (protects your sender reputation).")
    intended = c["contact"].get("email", "")
    if live:
        if not intended:
            raise RuntimeError("No email address for this business - use phone/WhatsApp.")
        to, subject = intended, m["subject"]
    else:
        to = env("TEST_EMAIL")
        if not to:
            raise RuntimeError("TEST_EMAIL missing in .env")
        subject = f"[TEST -> {intended or 'no email on file'}] {m['subject']}"
    msg_id = send_mail(to, subject, m["email"])
    log[lead_id] = {"name": c["name"], "run": run_path.name, "to": to, "intended_to": intended,
                    "test": not live, "msgid": msg_id, "subject": m["subject"],
                    "followups": [m.get("followup_1", ""), m.get("followup_2", "")],
                    "touches": 1, "first": u.now(), "last": u.now(), "times": [u.now()],
                    "status": "active"}
    u.save(SEND_LOG, log)
    return to


def send_emails(run_path, live=False, limit=5):
    companies = u.load(run_path / "companies.json", [])
    log = u.load(SEND_LOG, {})
    sent = 0
    for c in companies:
        if sent >= limit:
            break
        if c["lead_id"] in log or not (c.get("messages") or {}).get("email"):
            continue
        if live and not c["contact"].get("email"):
            continue
        try:
            to = send_one(run_path, c["lead_id"], live)
            print(f"   sent: {c['name']} -> {to}")
            sent += 1
        except RuntimeError as e:
            print(f"   stopped: {e}")
            if "cap" in str(e) or "Live sending" in str(e):
                break
            continue
        if sent < limit:
            time.sleep(random.uniform(45, 120) if live else random.uniform(2, 5))
    print(f"Emails sent: {sent} ({'LIVE' if live else 'TEST mode -> ' + env('TEST_EMAIL')})")
    return sent
