"""Step 9 - Follow-ups: after FOLLOWUP_DAYS (default 3 and 7 days) send a
short follow-up in the same email thread. Stop when the person replies,
the email bounces, or after 2 follow-ups. Run daily:  python run.py followups
"""

import email
import imaplib
import datetime as dt

from .config import env, env_int, is_live_allowed
from .sending import SEND_LOG, send_mail
from . import utils as u


def _imap():
    im = imaplib.IMAP4_SSL(env("IMAP_HOST", "imap.gmail.com"), timeout=60)
    im.login(env("SMTP_USER"), env("SMTP_PASS"))
    return im


def _select_all(im):
    for box in ('"[Gmail]/All Mail"', "INBOX"):
        if im.select(box, readonly=True)[0] == "OK":
            return


def replied(im, entry):
    """A reply = any message that references our email and is not one we sent."""
    ours = {entry["msgid"], *entry.get("followup_ids", [])}
    found = set()
    for hdr in ("In-Reply-To", "References"):
        typ, data = im.search(None, "HEADER", hdr, entry["msgid"])
        if typ == "OK":
            found |= set(data[0].split())
    for num in found:
        typ, msg = im.fetch(num, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
        if typ == "OK" and msg and msg[0]:
            mid = email.message_from_bytes(msg[0][1]).get("Message-ID", "").strip()
            if mid and mid not in ours:
                return True
    return False


def bounced(im, entry):
    since = dt.date.fromisoformat(entry["first"][:10]).strftime("%d-%b-%Y")
    typ, data = im.search(None, "FROM", "mailer-daemon", "SINCE", since)
    if typ != "OK":
        return False
    for num in data[0].split()[-20:]:
        typ, msg = im.fetch(num, "(BODY.PEEK[])")
        if typ == "OK" and msg and msg[0]:
            body = msg[0][1].decode("utf-8", "ignore")
            if entry["msgid"].strip("<>") in body:
                return True
    return False


def process_followups(live=False):
    days = [int(x) for x in env("FOLLOWUP_DAYS", "3,7").split(",")]
    log = u.load(SEND_LOG, {})
    active = {k: v for k, v in log.items() if v.get("status") == "active"}
    if not active:
        print("No active email threads.")
        return []
    if any(not v.get("test") for v in active.values()) and live and not is_live_allowed():
        raise RuntimeError("Live follow-ups need LIVE_SENDING_ENABLED=true in .env.")
    im = _imap()
    _select_all(im)
    actions = []
    try:
        for lid, e in active.items():
            if not e.get("test") and not live:
                continue  # real threads only move with --live
            if replied(im, e):
                e["status"] = "replied - stop"
            elif bounced(im, e):
                e["status"] = "bounced - stop"
            elif e["touches"] >= 3:
                e["status"] = "finished (2 follow-ups, no reply)"
            else:
                n = e["touches"]  # 1 -> first follow-up, 2 -> second
                wait = days[min(n - 1, len(days) - 1)]
                last = dt.datetime.fromisoformat(e["last"])
                if dt.datetime.now() - last < dt.timedelta(days=wait):
                    actions.append((e["name"], f"waiting (follow-up {n} due {(last + dt.timedelta(days=wait)):%d %b})"))
                    continue
                text = (e.get("followups") or ["", ""])[n - 1] or "Just bumping this up - would a short call this week work?"
                subject = ("" if e["subject"].lower().startswith("re:") else "Re: ") + e["subject"]
                if e.get("test"):
                    subject = f"[TEST follow-up {n} -> {e.get('intended_to') or 'no email'}] {subject}"
                mid = send_mail(e["to"], subject, text, in_reply_to=e["msgid"])
                e.setdefault("followup_ids", []).append(mid)
                e["touches"] += 1
                e["last"] = u.now()
                e.setdefault("times", []).append(u.now())
                actions.append((e["name"], f"follow-up {n} sent to {e['to']}"))
                continue
            actions.append((e["name"], e["status"]))
    finally:
        im.logout()
        u.save(SEND_LOG, log)
    for name, what in actions:
        print(f"   {name}: {what}")
    return actions
