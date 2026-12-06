"""Human Archive - Lead Finder (simple UI on top of the ha_agent pipeline).

Start: double-click start_app.bat  (or: streamlit run app.py)
Test mode only: emails go to TEST_EMAIL, DMs to TEST_LINKEDIN_URL.
"""

import contextlib
import io
import math
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT))
os.chdir(PROJECT)

from ha_agent import config, utils as u  # noqa: E402
from ha_agent.sheets import SHEET_COLUMNS, sheet_rows, write_outputs, first_channel  # noqa: E402
from ha_agent.sending import SEND_LOG  # noqa: E402
from ha_agent.linkedin import LI_LOG  # noqa: E402

st.set_page_config(page_title="Human Archive - Lead Finder", page_icon="🎥", layout="wide")


def flash(kind, text):
    st.session_state["flash"] = (kind, text)


def table_rows(companies):
    sends, dms = u.load(SEND_LOG, {}), u.load(LI_LOG, {})
    review = u.load(run_path / "review.json", {})
    rows = []
    for c in companies:
        k = c.get("contact") or {}
        s, d = sends.get(c["lead_id"]), dms.get(c["lead_id"])
        rows.append({
            "Rank": c["rank"], "Priority": c["priority"], "Business": c["name"],
            "Type": c["assessment"].get("business_type", ""), "City": c["city"], "Sites": c["sites"],
            "Workers": c["assessment"].get("workers_estimate", 0),
            "Contact": ", ".join(x for x in (k.get("name"), k.get("title")) if x) or "Not found",
            "Phone": u.pretty_phone(c.get("phone")), "Email": k.get("email", ""),
            "Channel": first_channel(c), "Score": c["lead_score"],
            "Verified": c["verification_status"],
            "Link": c.get("website") or c.get("maps_link"),
            "Email sent": (s["status"] + (" (test)" if s.get("test") else "")) if s else "",
            "DM": (d["status"] + (" (test)" if d.get("test") else "")) if d else "",
            "Checked": "Yes" if review.get(c["lead_id"], {}).get("checked") else "No",
        })
    return pd.DataFrame(rows)


def show_table(df, key):
    c1, c2, c3 = st.columns([1, 1, 3], vertical_alignment="bottom")
    size = c1.selectbox("Rows per page", [10, 25, 50], key=f"{key}_size")
    pages = max(1, math.ceil(len(df) / size))
    page = c2.number_input("Page", 1, pages, 1, key=f"{key}_page")
    start = (page - 1) * size
    c3.caption(f"Showing {start + 1}–{min(start + size, len(df))} of {len(df)} leads · page {page} of {pages}")
    st.dataframe(df.iloc[start:start + size], hide_index=True, width="stretch",
                 column_config={"Link": st.column_config.LinkColumn("Link", display_text="open"),
                                "Score": st.column_config.ProgressColumn("Score", min_value=0,
                                                                         max_value=150, format="%.0f")})


class LiveLog(io.TextIOBase):
    def __init__(self, box, table_box, partial):
        self.box, self.table_box, self.partial, self.text, self.mtime = box, table_box, partial, "", None

    def write(self, s):
        self.text += s
        self.box.code(self.text[-3000:] or " ", language=None)
        try:
            m = self.partial.stat().st_mtime
            if m != self.mtime:
                self.mtime = m
                rows = u.load(self.partial, {}).get("rows", [])
                if rows:
                    self.table_box.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        except FileNotFoundError:
            pass
        return len(s)


# ------------------------------------------------------------------ inputs
st.title("🎥 Human Archive · Lead Finder")
st.caption("TEST MODE: emails go to " + (config.env("TEST_EMAIL") or "TEST_EMAIL (not set)")
           + " and LinkedIn DMs to your TEST_LINKEDIN_URL - never to the businesses.")
if not config.env("GEMINI_API_KEY"):
    st.error("GEMINI_API_KEY is missing - add it to .env.")
    st.stop()
if "flash" in st.session_state:
    kind, text = st.session_state.pop("flash")
    getattr(st, kind)(text)

mk = config.markets()
options = [m.get("label", k) for k, m in mk.items()]
options += [c for m in mk.values() for c in m.get("cities", []) if c not in options]
industry_key, cfg = config.resolve_industry(os.getenv("UI_INDUSTRY", "Repair and Servicing"))

with st.container(border=True):
    c1, c2, c3 = st.columns([3, 2, 2], vertical_alignment="bottom")
    choice = c1.selectbox("City", options + ["Other city…"])
    city = c1.text_input("City name") if choice == "Other city…" else choice
    count = c2.number_input("How many leads", min_value=1, max_value=50, value=5, step=1)
    find = c3.button("🔍 Find leads", type="primary", width="stretch", disabled=not city)
    st.caption(f"Industry: {cfg['label']} · about {max(5, int(count))}-{max(10, int(count) * 1)} min. Nothing is sent while searching.")

run_path = config.run_dir(industry_key, city) if city else None

if find:
    from ha_agent.pipeline import run
    st.subheader(f"Finding leads in {city}…")
    table_box = st.empty()
    with st.status("Working… keep this tab open.", expanded=True) as status:
        live = LiveLog(st.empty(), table_box, run_path / "partial.json")
        try:
            with contextlib.redirect_stdout(live):
                run(cfg["label"], city, int(count), log=print)
            status.update(label="Done!", state="complete")
            flash("success", f"Done - {int(count)} ranked leads for {city}.")
        except Exception as e:
            status.update(label="Stopped", state="error")
            flash("error", f"Something went wrong: {e}")
    st.rerun()

# ------------------------------------------------------------------ table
companies = u.load(run_path / "companies.json", []) if run_path else []
summary = u.load(run_path / "run_log.json", {}) if run_path else {}
st.subheader(f"Leads · {city}")
if not companies:
    st.info("No leads yet. Choose a city and how many, then click **Find leads**.")
    st.stop()

st.caption(f"{summary.get('raw_places', '?')} places found → {summary.get('verified', '?')} verified → "
           f"{len(companies)} ranked · {summary.get('seconds_total', 0) / 60:.0f} min · "
           f"est. ${summary.get('estimated_cost_usd', {}).get('total_usd', 0):.3f} · "
           f"updated {str(summary.get('time', ''))[:16].replace('T', ' ')}")
show_table(table_rows(companies), f"t_{city}")

review = u.load(run_path / "review.json", {})
sheet_csv = u.df(sheet_rows(companies, review)).reindex(columns=SHEET_COLUMNS).to_csv(index=False).encode("utf-8-sig")
d1, d2 = st.columns(2)
d1.download_button("⬇ Sheet (15 columns)", sheet_csv, file_name=f"leads_{config.slug(city)}.csv", mime="text/csv")
if (run_path / "verification_report.csv").exists():
    d2.download_button("⬇ Verification report", (run_path / "verification_report.csv").read_bytes(),
                       file_name=f"verification_{config.slug(city)}.csv", mime="text/csv")

# ------------------------------------------------------------------ one lead
st.subheader("Review & send (test mode)")
labels = [f"{c['rank']}. {c['name']} ({c['city']})" for c in companies]
pick = st.selectbox("Lead", labels)
c = companies[labels.index(pick)]
lid, k, m = c["lead_id"], c.get("contact") or {}, c.get("messages") or {}
r = review.get(lid, {})

left, right = st.columns([2, 1])
with right:
    st.markdown(f"**{c['name']}** · {c['priority']} priority · score {c['lead_score']}")
    st.write(c["verification_status"])
    st.write("👤", ", ".join(x for x in (k.get("name"), k.get("title")) if x) or "Owner not found - ask for the owner")
    if k.get("source_url") and k.get("name"):
        st.caption(f"Source: {k.get('source')} - {k['source_url']}")
    if c.get("phone"):
        st.write("📞", u.pretty_phone(c.get("phones_all") or c["phone"]))
    if k.get("email"):
        st.write("✉", k["email"])
    st.write("🔗", c.get("website") or c.get("maps_link"))
    st.caption(c["assessment"].get("why", ""))
    st.caption("Workers: ~" + str(c["assessment"].get("workers_estimate")) + " - " + str(c["assessment"].get("workers_basis", "")))
    checked = st.checkbox("✅ Checked by me (I opened the link / called)", value=bool(r.get("checked")), key=f"chk_{lid}")
    if checked != bool(r.get("checked")):
        review.setdefault(lid, {})["checked"] = checked
        u.save(run_path / "review.json", review)
        write_outputs(run_path, companies, [])
        st.rerun()

with left:
    with st.form(f"f_{lid}"):
        subject = st.text_input("Subject", m.get("subject", ""))
        body = st.text_area("Email", m.get("email", ""), height=170)
        dm = st.text_area("LinkedIn DM", m.get("linkedin", ""), height=120, max_chars=600)
        if st.form_submit_button("💾 Save edits"):
            changed = [n for n, old, new in (("subject", m.get("subject"), subject), ("email", m.get("email"), body),
                                             ("LinkedIn DM", m.get("linkedin"), dm)) if (old or "") != new]
            if changed:
                c["messages"] = {**m, "subject": u.strip_links(subject), "email": u.strip_links(body),
                                 "linkedin": u.strip_links(dm)}
                u.save(run_path / "companies.json", companies)
                prev = set(filter(None, str(r.get("edited", "")).replace("rewrote ", "").split(", ")))
                review.setdefault(lid, {})["edited"] = "rewrote " + ", ".join(sorted(prev | set(changed)))
                u.save(run_path / "review.json", review)
                write_outputs(run_path, companies, [])
                flash("success", f"Saved ({', '.join(changed)}). 'Edited by hand' updated.")
            st.rerun()

    sends, dms = u.load(SEND_LOG, {}), u.load(LI_LOG, {})
    b1, b2 = st.columns(2)
    if b1.button("📨 Send test email to me", disabled=lid in sends,
                 help=f"Goes to {config.env('TEST_EMAIL')} only."):
        try:
            from ha_agent.sending import send_one
            flash("success", f"Test email sent to {send_one(run_path, lid, live=False)}.")
        except Exception as e:
            flash("error", str(e))
        st.rerun()
    if b2.button("💬 Send test LinkedIn DM", disabled=dms.get(lid, {}).get("status") == "sent",
                 help="Opens Chrome on TEST_LINKEDIN_URL, types the DM; you click Send."):
        try:
            from ha_agent.linkedin import send_dm
            target, status = send_dm(run_path, lid, live=False)
            flash("success" if status == "sent" else "warning", f"LinkedIn DM to {target}: {status}")
        except Exception as e:
            flash("error", str(e))
        st.rerun()
    if lid in sends:
        b1.caption(f"Emailed {sends[lid]['to']} · {sends[lid]['status']} · touches {sends[lid]['touches']}")

with st.expander("🔄 Replies & follow-ups"):
    st.caption(f"Follow-ups after {config.env('FOLLOWUP_DAYS', '3,7')} days; stop on reply, bounce or after 2.")
    if st.button("Check replies & send due follow-ups"):
        try:
            from ha_agent.followups import process_followups
            out = process_followups(live=False)
            flash("info", "\n".join(f"{n}: {w}" for n, w in out) or "No active threads.")
        except Exception as e:
            flash("error", f"Couldn't check Gmail: {e}")
        st.rerun()
