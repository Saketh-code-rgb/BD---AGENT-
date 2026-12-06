"""Step 10 - Output: the exact 15-column sheet, a detailed tracker, the
verification report, and optional Google Sheets upload (CSV is always
written, so the Sheet is never a single point of failure)."""

import re
from pathlib import Path

from .config import env, env_path
from .sending import SEND_LOG
from .linkedin import LI_LOG
from . import utils as u

SHEET_COLUMNS = [
    "Rank", "Company name + website/Maps link", "Type of business", "City and number of sites",
    "Approx. number of hands-on workers (+ how estimated)", "Hands-on work we could record (2-3 tasks)",
    "Why this company", "Person to contact (name + title)", "Backup contact", "Source",
    "First channel (LinkedIn/email/phone/WhatsApp/walk-in/referral)", "Opening email / DM",
    "Priority", "Checked by you (Yes/No)", "Edited by hand (Yes/No + what changed)",
]


def first_channel(c):
    k = c.get("contact") or {}
    if k.get("email") and k.get("email_note") != "company inbox" and k.get("name"):
        return "Email"
    if k.get("linkedin"):
        return "LinkedIn"
    if k.get("email"):
        return "Email (company inbox)"
    if u.is_indian_mobile(c.get("phone")):
        return "WhatsApp"
    if c.get("phone"):
        return "Phone"
    return "Walk-in"


def _person(p):
    if not p:
        return "Not found - flagged for manual research"
    who = ", ".join(x for x in (p.get("name"), p.get("title")) if x) or "Owner (name not found) - ask for the owner"
    reach = " | ".join(x for x in (p.get("email"), p.get("linkedin"), u.pretty_phone(p.get("phone"))) if x)
    src = f" [source: {p.get('source')} {p.get('source_url', '')}]".rstrip() if p.get("name") else ""
    return who + (f" | {reach}" if reach else "") + src


def review_state(run_path):
    return u.load(run_path / "review.json", {})


def sheet_rows(companies, review=None):
    review = review or {}
    rows = []
    for c in companies:
        a, m = c["assessment"], c.get("messages") or {}
        r = review.get(c["lead_id"], {})
        link = c.get("website") or c.get("maps_link") or c.get("source_url", "")
        if c.get("website") and c.get("maps_link"):
            link = f"{c['website']} | Maps: {c['maps_link']}"
        rows.append({
            "Rank": c["rank"],
            "Company name + website/Maps link": f"{c['name']} - {link}",
            "Type of business": a.get("business_type", c.get("category", "")),
            "City and number of sites": (f"{c['city']} (also {', '.join(x for x in c.get('branch_cities', []) if x != c['city'])})"
                                         if len(c.get("branch_cities") or []) > 1 else c["city"])
                                        + f" - {c['sites']} site(s)",
            "Approx. number of hands-on workers (+ how estimated)":
                f"~{a.get('workers_estimate', 0)} ({a.get('workers_basis', 'not stated')})",
            "Hands-on work we could record (2-3 tasks)": "; ".join(a.get("tasks", [])),
            "Why this company": f"{a.get('why', '')} [score {c['lead_score']}/100+: "
                                + ", ".join(f"{k} {v}" for k, v in c["score_breakdown"].items()) + "]",
            "Person to contact (name + title)": _person(c.get("contact")),
            "Backup contact": _person(c.get("backup")) if c.get("backup") else "None found",
            "Source": f"{c['source']}: {c['source_url']} | Verification: {c['verification_status']}",
            "First channel (LinkedIn/email/phone/WhatsApp/walk-in/referral)": first_channel(c),
            "Opening email / DM": (f"Subject: {m.get('subject', '')}\n\n{m.get('email', '')}"
                                   f"\n\n--- LinkedIn DM ---\n{m.get('linkedin', '')}"),
            "Priority": c["priority"],
            "Checked by you (Yes/No)": "Yes" if r.get("checked") else "No",
            "Edited by hand (Yes/No + what changed)":
                f"Yes - {r['edited']}" if r.get("edited") else "No",
        })
    return rows


def tracker_rows(companies):
    sends, dms = u.load(SEND_LOG, {}), u.load(LI_LOG, {})
    rows = []
    for c in companies:
        a, k, m = c["assessment"], c.get("contact") or {}, c.get("messages") or {}
        b = c.get("backup") or {}
        s, d = sends.get(c["lead_id"], {}), dms.get(c["lead_id"], {})
        rows.append({
            "rank": c["rank"], "priority": c["priority"], "lead_score": c["lead_score"],
            "qualification": c["qualification"], "fit_score": a.get("fit_score"),
            "score_breakdown": "; ".join(f"{x}={y}" for x, y in c["score_breakdown"].items()),
            "company": c["name"], "business_type": a.get("business_type"), "city": c["city"],
            "sites": c["sites"], "address": c.get("address"), "website": c.get("website"),
            "maps_link": c.get("maps_link"), "phone": u.pretty_phone(c.get("phones_all") or c.get("phone")),
            "emails_found": "; ".join(c.get("emails", [])),
            "workers_estimate": a.get("workers_estimate"), "workers_basis": a.get("workers_basis"),
            "tasks": "; ".join(a.get("tasks", [])), "why": a.get("why"),
            "decision_speed": a.get("decision_speed"),
            "contact_name": k.get("name"), "contact_title": k.get("title"), "contact_email": k.get("email"),
            "contact_linkedin": k.get("linkedin"), "contact_source": k.get("source"),
            "contact_source_url": k.get("source_url"), "contact_confidence": k.get("confidence"),
            "contact_note": k.get("note"),
            "backup_name": b.get("name"), "backup_title": b.get("title"), "backup_email": b.get("email"),
            "backup_source_url": b.get("source_url"),
            "source": c["source"], "source_url": c["source_url"],
            "verification_status": c["verification_status"],
            "verification_confidence": c["verification_confidence"],
            "verification_notes": c["verification_notes"],
            "first_channel": first_channel(c),
            "email_subject": m.get("subject"), "email_body": m.get("email"),
            "linkedin_dm": m.get("linkedin"), "followup_1": m.get("followup_1"),
            "followup_2": m.get("followup_2"),
            "email_status": (s.get("status", "") + (" (test)" if s.get("test") else "")) if s else "not sent",
            "email_touches": s.get("touches", 0), "email_last": s.get("last", ""),
            "linkedin_status": (d.get("status", "") + (" (test)" if d.get("test") else "")) if d else "not sent",
            "lead_id": c["lead_id"],
        })
    return rows


def verification_rows(checked):
    from .verification import CHECKS
    rows = []
    for c in checked:
        ch = c.get("checks", {})
        rows.append({"company": c["name"], "city": c["city"], "source_url": c["source_url"],
                     **{k: ch.get(k, "N/A") for k in CHECKS},
                     "result": "KEPT" if c.get("verified") else "DROPPED",
                     "status": c.get("verification_status", ""),
                     "in_final_list": "Yes" if c.get("rank") and c.get("in_final") else "No",
                     "notes": c.get("verification_notes", "")})
    return rows


def write_outputs(run_path, final, checked):
    review = review_state(run_path)
    out = {
        "sheet": u.write_csv(u.df(sheet_rows(final, review)).reindex(columns=SHEET_COLUMNS),
                             run_path / "sheet.csv"),
        "tracker": u.write_csv(u.df(tracker_rows(final)), run_path / "tracker_full.csv"),
        "verification": (u.write_csv(u.df(verification_rows(checked)), run_path / "verification_report.csv")
                         if checked else run_path / "verification_report.csv"),  # UI edits keep the report
    }
    return out


# Column widths (px) for the 15 columns, in order.
_WIDTHS = [56, 250, 170, 170, 240, 250, 320, 210, 210, 250, 130, 560, 92, 96, 170]
_PRIORITY = {"High": ((0.99, 0.89, 0.87), (0.71, 0.16, 0.11)),
             "Medium": ((1.0, 0.95, 0.83), (0.62, 0.42, 0.0)),
             "Low": ((0.91, 0.93, 0.96), (0.33, 0.37, 0.45))}


def _tidy(col, value):
    """Shorter, line-broken text for the Google Sheet (CSV keeps the raw form)."""
    v = re.sub(r"&g_mp=[^\s|]*", "", str(value))  # Maps tracking parameter: noise
    if col == "Opening email / DM":
        v = re.sub(r"\n\s*\n+", "\n", v).replace("\n--- LinkedIn DM ---\n", "\n\nLINKEDIN DM\n")
    if col == "Source":
        v = v.replace(" | ", "\n")
    if col == "Company name + website/Maps link":
        name, _, links = v.partition(" - http")
        if links:
            v = name + "\n" + ("http" + links).replace(" | Maps: ", "\nMaps: ")
    return v


def _rgb(t):
    return {"red": t[0], "green": t[1], "blue": t[2]}


def _style(sh, ws, values):
    """Make the tab readable: wrapped text inside each cell, fixed widths, a dark
    header, zebra rows, coloured priority chips, bold company names."""
    sid, n, ncol = ws.id, len(values), len(SHEET_COLUMNS)
    meta = sh.fetch_sheet_metadata({"fields": "sheets(properties.sheetId,bandedRanges.bandedRangeId,conditionalFormats)"})
    reqs = []
    for sheet in meta["sheets"]:
        if sheet["properties"]["sheetId"] == sid:
            reqs += [{"deleteBanding": {"bandedRangeId": b["bandedRangeId"]}} for b in sheet.get("bandedRanges", [])]
    rng = lambda r0, r1, c0=0, c1=ncol: {"sheetId": sid, "startRowIndex": r0, "endRowIndex": r1, "startColumnIndex": c0, "endColumnIndex": c1}
    reqs += [
        {"updateSheetProperties": {"properties": {"sheetId": sid, "gridProperties": {"frozenRowCount": 1, "frozenColumnCount": 2, "hideGridlines": True},
                                                  "tabColorStyle": {"rgbColor": _rgb((0.95, 0.36, 0.25))}},
                                   "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount,gridProperties.hideGridlines,tabColorStyle"}},
        # body: wrap inside the cell, top-aligned, comfortable padding
        {"repeatCell": {"range": rng(1, n + 1), "cell": {"userEnteredFormat": {
            "wrapStrategy": "WRAP", "verticalAlignment": "TOP", "horizontalAlignment": "LEFT",
            "padding": {"top": 6, "bottom": 6, "left": 8, "right": 8},
            "textFormat": {"fontFamily": "Arial", "fontSize": 10, "bold": False, "foregroundColorStyle": {"rgbColor": _rgb((0.15, 0.17, 0.22))}}}},
            "fields": "userEnteredFormat(wrapStrategy,verticalAlignment,horizontalAlignment,padding,textFormat)"}},
        # header
        {"repeatCell": {"range": rng(0, 1), "cell": {"userEnteredFormat": {
            "backgroundColorStyle": {"rgbColor": _rgb((0.11, 0.12, 0.18))}, "wrapStrategy": "WRAP",
            "verticalAlignment": "MIDDLE", "horizontalAlignment": "CENTER", "padding": {"top": 8, "bottom": 8, "left": 6, "right": 6},
            "textFormat": {"fontFamily": "Arial", "fontSize": 10, "bold": True, "foregroundColorStyle": {"rgbColor": _rgb((1, 1, 1))}}}},
            "fields": "userEnteredFormat(backgroundColorStyle,wrapStrategy,verticalAlignment,horizontalAlignment,padding,textFormat)"}},
        {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "ROWS", "startIndex": 0, "endIndex": 1},
                                       "properties": {"pixelSize": 78}, "fields": "pixelSize"}},
        # zebra rows
        {"addBanding": {"bandedRange": {"range": rng(1, n + 1), "rowProperties": {
            "firstBandColorStyle": {"rgbColor": _rgb((1, 1, 1))}, "secondBandColorStyle": {"rgbColor": _rgb((0.965, 0.97, 0.985))}}}}},
        # thin row separators and an accent line under the header
        {"updateBorders": {"range": rng(1, n + 1), "innerHorizontal": {"style": "SOLID", "colorStyle": {"rgbColor": _rgb((0.88, 0.89, 0.92))}},
                           "bottom": {"style": "SOLID", "colorStyle": {"rgbColor": _rgb((0.88, 0.89, 0.92))}}}},
        {"updateBorders": {"range": rng(0, 1), "bottom": {"style": "SOLID_THICK", "colorStyle": {"rgbColor": _rgb((0.95, 0.36, 0.25))}}}},
    ]
    for i, w in enumerate(_WIDTHS[:ncol]):
        reqs.append({"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
                                                   "properties": {"pixelSize": w}, "fields": "pixelSize"}})
    # short columns centred: Rank, First channel, Priority, Checked
    for c in (0, 10, 12, 13, 14):
        reqs.append({"repeatCell": {"range": rng(1, n + 1, c, c + 1), "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER", "verticalAlignment": "TOP"}},
                                    "fields": "userEnteredFormat(horizontalAlignment,verticalAlignment)"}})
    reqs.append({"repeatCell": {"range": rng(1, n + 1, 11, 12), "cell": {"userEnteredFormat": {"textFormat": {"fontSize": 9}}},
                                "fields": "userEnteredFormat.textFormat.fontSize"}})
    reqs.append({"repeatCell": {"range": rng(1, n + 1, 0, 1), "cell": {"userEnteredFormat": {"textFormat": {"bold": True, "fontSize": 12}}},
                                "fields": "userEnteredFormat.textFormat(bold,fontSize)"}})
    for r, row in enumerate(values, start=1):
        bg, fg = _PRIORITY.get(row[12], _PRIORITY["Low"])
        reqs.append({"repeatCell": {"range": rng(r, r + 1, 12, 13), "cell": {"userEnteredFormat": {
            "backgroundColorStyle": {"rgbColor": _rgb(bg)}, "textFormat": {"bold": True, "foregroundColorStyle": {"rgbColor": _rgb(fg)}}}},
            "fields": "userEnteredFormat(backgroundColorStyle,textFormat.bold,textFormat.foregroundColorStyle)"}})
        name_len = len(row[1].split("\n")[0])
        reqs.append({"updateCells": {"range": rng(r, r + 1, 1, 2), "rows": [{"values": [{
            "userEnteredValue": {"stringValue": row[1]},
            "textFormatRuns": [{"startIndex": 0, "format": {"bold": True, "fontSize": 11}}]
                              + ([{"startIndex": name_len, "format": {"bold": False, "fontSize": 9, "foregroundColorStyle": {"rgbColor": _rgb((0.16, 0.38, 0.85))}}}]
                                 if name_len < len(row[1]) else [])}]}],
            "fields": "userEnteredValue,textFormatRuns"}})
    # let every row grow to fit its wrapped text
    reqs.append({"autoResizeDimensions": {"dimensions": {"sheetId": sid, "dimension": "ROWS", "startIndex": 1, "endIndex": n + 1}}})
    sh.batch_update({"requests": reqs})


def export_google_sheet(run_path, final, title):
    """Upload the 15 columns to Google Sheets (needs a service account JSON
    and the sheet shared with that account). Returns URL or None."""
    sa, sheet_id = env_path("GOOGLE_SERVICE_ACCOUNT_FILE", "keys/google-service-account.json"), env("GOOGLE_SHEET_ID")
    if not sheet_id or not Path(sa).is_file():
        print("   Google Sheets not configured - CSV written instead (see README).")
        return None
    try:
        import gspread
        gc = gspread.service_account(filename=sa)
        sh = gc.open_by_key(sheet_id)
        try:
            ws = sh.worksheet(title[:90])
            ws.clear()
        except gspread.WorksheetNotFound:
            ws = sh.add_worksheet(title=title[:90], rows=len(final) + 5, cols=len(SHEET_COLUMNS))
        rows = sheet_rows(final, review_state(run_path))
        values = [[_tidy(c, r[c]) for c in SHEET_COLUMNS] for r in rows]
        ws.update([SHEET_COLUMNS] + values)
        try:
            _style(sh, ws, values)
        except Exception as e:  # styling is cosmetic: never fail the export over it
            u.log_error("sheets-style", title, e)
        print(f"   Google Sheet updated: tab '{title[:90]}'")
        return sh.url
    except Exception as e:
        u.log_error("sheets", title, e)
        print(f"   Google Sheets failed ({e}) - CSV is still available.")
        return None
