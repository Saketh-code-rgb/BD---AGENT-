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
_WIDTHS = [78, 260, 170, 170, 240, 250, 320, 240, 220, 250, 160, 640, 104, 108, 150]
_YES, _NO = ((0.86, 0.96, 0.90), (0.07, 0.48, 0.29)), ((0.95, 0.95, 0.97), (0.45, 0.48, 0.56))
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
    if col == "Why this company":  # the score breakdown, in plain words
        m = re.search(r"\s*\[score ([\d.]+)/100\+: rubric_fit ([\d.]+)[^\]]*\]", v)
        if m:
            v = v[:m.start()].rstrip() + f"\n\nScore {float(m[1]):.0f} · fit {float(m[2]):.0f}/100"
    if col in ("Person to contact (name + title)", "Backup contact"):
        m = re.search(r"\s*\[source: ([^\]]*?)\s*(https?://\S+)?\]\s*$", v)
        src = ""
        if m:
            label, url = m[1].strip(), m[2] or ""
            v = v[:m.start()]
            src = f"\nSource: {label}" + (f"\n{url}" if url and url not in v else "")
        v = v.replace(" | ", "\n") + src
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
                                       "properties": {"pixelSize": 84}, "fields": "pixelSize"}},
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
        for c in (13, 14):  # Checked by you / Edited by hand as coloured chips
            bg, fg = _YES if row[c].strip().lower().startswith("y") else _NO
            reqs.append({"repeatCell": {"range": rng(r, r + 1, c, c + 1), "cell": {"userEnteredFormat": {
                "backgroundColorStyle": {"rgbColor": _rgb(bg)}, "textFormat": {"bold": True, "foregroundColorStyle": {"rgbColor": _rgb(fg)}}}},
                "fields": "userEnteredFormat(backgroundColorStyle,textFormat.bold,textFormat.foregroundColorStyle)"}})
        # email cell: subject line and the DM label in bold
        mail, runs = row[11], []
        first = mail.find("\n")
        if mail.startswith("Subject:") and first > 0:
            runs += [{"startIndex": 0, "format": {"bold": True, "fontSize": 9}}, {"startIndex": first, "format": {"bold": False, "fontSize": 9}}]
        dm = mail.find("LINKEDIN DM")
        if dm > 0:
            runs += [{"startIndex": dm, "format": {"bold": True, "fontSize": 9, "foregroundColorStyle": {"rgbColor": _rgb((0.04, 0.4, 0.76))}}},
                     {"startIndex": dm + len("LINKEDIN DM"), "format": {"bold": False, "fontSize": 9}}]
        if runs:
            reqs.append({"updateCells": {"range": rng(r, r + 1, 11, 12), "rows": [{"values": [{
                "userEnteredValue": {"stringValue": mail}, "textFormatRuns": runs}]}], "fields": "userEnteredValue,textFormatRuns"}})
        name_len = len(row[1].split("\n")[0])
        reqs.append({"updateCells": {"range": rng(r, r + 1, 1, 2), "rows": [{"values": [{
            "userEnteredValue": {"stringValue": row[1]},
            "textFormatRuns": [{"startIndex": 0, "format": {"bold": True, "fontSize": 11}}]
                              + ([{"startIndex": name_len, "format": {"bold": False, "fontSize": 9, "foregroundColorStyle": {"rgbColor": _rgb((0.16, 0.38, 0.85))}}}]
                                 if name_len < len(row[1]) else [])}]}],
            "fields": "userEnteredValue,textFormatRuns"}})
    # let every row grow to fit its wrapped text; filter buttons on the header
    reqs.append({"autoResizeDimensions": {"dimensions": {"sheetId": sid, "dimension": "ROWS", "startIndex": 1, "endIndex": n + 1}}})
    reqs.append({"setBasicFilter": {"filter": {"range": rng(0, n + 1)}}})
    sh.batch_update({"requests": reqs})


def _about(sh, run_path, final, title):
    """A second tab that explains the sheet: run summary, legend, links."""
    import gspread
    log = u.load(run_path / "run_log.json", {})
    pri = {p: sum(1 for c in final if c.get("priority") == p) for p in ("High", "Medium", "Low")}
    named = sum(1 for c in final if (c.get("contact") or {}).get("name"))
    checked = sum(1 for r in review_state(run_path).values() if r.get("checked"))
    links = [x.split("|", 1) for x in env("SHEET_ABOUT_LINKS").split(";") if "|" in x]
    cost = log.get("estimated_cost_usd", 0)
    cost = cost.get("total_usd", 0) if isinstance(cost, dict) else cost or 0
    rows = [[f"{title} - {len(final)} ranked leads"],
            [f"Generated by the Human Archive BD agent · {str(log.get('time', ''))[:10]}"], [""],
            ["RUN SUMMARY", ""],
            ["Places found", f"{log.get('raw_places', 0):,} ({log.get('candidates', 0):,} unique)"],
            ["Businesses checked", f"{log.get('checked', '')} ({log.get('verified', '')} verified, {log.get('dropped', '')} dropped)"],
            ["Ranked leads", f"{len(final)}: {pri['High']} High, {pri['Medium']} Medium, {pri['Low']} Low"],
            ["Named decision-makers", f"{named} with a source link; {len(final) - named} marked 'ask for owner' (never guessed)"],
            ["Spot-checked by hand", f"{checked} rows (column N)"],
            ["Run time / cost", f"{round(log.get('seconds_total', 0) / 60)} min · ${cost:.2f}"], [""],
            ["HOW TO READ IT", ""],
            ["Priority", "Top 30% by score = High, next 40% = Medium, rest = Low"],
            ["Score", "Fit to the industry rubric + sites (chains first) + decides fast + website/email/phone + named contact"],
            ["Source", "Every business has a Google Maps or website link; every person has the link they were found on"],
            ["Filter", "Use the filter buttons in the header row of the leads tab to sort or filter"]]
    if links:
        rows += [[""], ["LINKS", ""]] + [[k.strip(), f'=HYPERLINK("{v.strip()}","{v.strip()}")'] for k, v in links]
    try:
        ws = sh.worksheet("About this sheet"); ws.clear()
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(title="About this sheet", rows=40, cols=2)
    ws.update([r + [""] * (2 - len(r)) for r in rows], value_input_option="USER_ENTERED")
    sid, n = ws.id, len(rows)
    rng = lambda r0, r1, c0=0, c1=2: {"sheetId": sid, "startRowIndex": r0, "endRowIndex": r1, "startColumnIndex": c0, "endColumnIndex": c1}
    fmt = lambda r, f, fields: {"repeatCell": {"range": r, "cell": {"userEnteredFormat": f}, "fields": f"userEnteredFormat({fields})"}}
    reqs = [{"updateSheetProperties": {"properties": {"sheetId": sid, "index": 1, "gridProperties": {"hideGridlines": True},
                                                      "tabColorStyle": {"rgbColor": _rgb((0.11, 0.12, 0.18))}},
                                       "fields": "index,gridProperties.hideGridlines,tabColorStyle"}},
            fmt(rng(0, n), {"wrapStrategy": "WRAP", "verticalAlignment": "MIDDLE", "padding": {"top": 6, "bottom": 6, "left": 12, "right": 12},
                            "textFormat": {"fontFamily": "Arial", "fontSize": 11, "foregroundColorStyle": {"rgbColor": _rgb((0.15, 0.17, 0.22))}}},
                "wrapStrategy,verticalAlignment,padding,textFormat"),
            fmt(rng(0, 1), {"textFormat": {"fontFamily": "Arial", "fontSize": 18, "bold": True}}, "textFormat"),
            fmt(rng(1, 2), {"textFormat": {"fontFamily": "Arial", "fontSize": 10, "italic": True, "foregroundColorStyle": {"rgbColor": _rgb((0.45, 0.48, 0.56))}}}, "textFormat"),
            fmt(rng(3, n, 0, 1), {"textFormat": {"fontFamily": "Arial", "fontSize": 11, "bold": True}}, "textFormat"),
            {"mergeCells": {"range": rng(0, 1), "mergeType": "MERGE_ALL"}}, {"mergeCells": {"range": rng(1, 2), "mergeType": "MERGE_ALL"}},
            {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": 0, "endIndex": 1}, "properties": {"pixelSize": 230}, "fields": "pixelSize"}},
            {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": 1, "endIndex": 2}, "properties": {"pixelSize": 720}, "fields": "pixelSize"}}]
    for i, r in enumerate(rows):  # section headings as dark bars
        if r[0] in ("RUN SUMMARY", "HOW TO READ IT", "LINKS"):
            reqs.append(fmt(rng(i, i + 1), {"backgroundColorStyle": {"rgbColor": _rgb((0.11, 0.12, 0.18))},
                                            "textFormat": {"bold": True, "fontSize": 10, "foregroundColorStyle": {"rgbColor": _rgb((1, 1, 1))}}},
                            "backgroundColorStyle,textFormat"))
            reqs.append({"updateBorders": {"range": rng(i, i + 1), "bottom": {"style": "SOLID_MEDIUM", "colorStyle": {"rgbColor": _rgb((0.95, 0.36, 0.25))}}}})
        elif len(r) > 1 and r[1].startswith("=HYPERLINK"):
            reqs.append(fmt(rng(i, i + 1, 1, 2), {"textFormat": {"underline": True, "foregroundColorStyle": {"rgbColor": _rgb((0.07, 0.36, 0.85))}}}, "textFormat"))
            reqs.append({"updateBorders": {"range": rng(i, i + 1), "bottom": {"style": "SOLID", "colorStyle": {"rgbColor": _rgb((0.9, 0.91, 0.94))}}}})
        elif i > 3 and r[0]:
            reqs.append({"updateBorders": {"range": rng(i, i + 1), "bottom": {"style": "SOLID", "colorStyle": {"rgbColor": _rgb((0.9, 0.91, 0.94))}}}})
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
            _about(sh, run_path, final, title)
        except Exception as e:  # styling is cosmetic: never fail the export over it
            u.log_error("sheets-style", title, e)
            print(f"   (sheet styling skipped: {e})")
        print(f"   Google Sheet updated: tab '{title[:90]}'")
        return sh.url
    except Exception as e:
        u.log_error("sheets", title, e)
        print(f"   Google Sheets failed ({e}) - CSV is still available.")
        return None
