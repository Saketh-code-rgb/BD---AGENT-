"""Human Archive BD Agent - web front end.

Start it by double-clicking start_app.bat, or in a terminal:
    .venv\\Scripts\\streamlit run app.py
"""

import io
import json
import os
import sys
import contextlib
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT))
os.chdir(PROJECT)

import agent  # noqa: E402  (same folder)

st.set_page_config(page_title="Human Archive BD Agent", page_icon="🎥", layout="wide")


# ---------------------------------------------------------------- helpers

class LiveLog(io.TextIOBase):
    """Sends everything agent.py prints to a box on the page."""

    def __init__(self, box):
        self.box, self.text = box, ""

    def write(self, s):
        self.text += s
        self.box.code(self.text[-6000:] or " ", language=None)
        return len(s)


def runs():
    """Finished runs: {label: (industry, city, folder)}."""
    found = {}
    for folder in agent.list_runs():
        report = agent.load(folder / "report.json", {})
        companies = agent.load(folder / "companies.json", [])
        industry = report.get("industry") or (companies[0].get("industry") if companies else "")
        city = report.get("city") or (companies[0].get("city") if companies else folder.name)
        if industry and city:
            found[f"{city}  ·  {industry}"] = (industry, city, folder)
    return found


def key_status():
    return {k: bool(os.getenv(k)) for k in
            ("GEMINI_API_KEY", "HUNTER_API_KEY", "SMTP_USER", "SMTP_PASS", "TEST_EMAIL")}


# ---------------------------------------------------------------- sidebar

st.sidebar.title("🎥 Human Archive")
st.sidebar.caption("Business development agent")

industries = agent.load_industries()
markets = agent.load_config().get("markets") or {}

st.sidebar.subheader("Keys (.env)")
for k, ok in key_status().items():
    st.sidebar.write(("✅ " if ok else "⬜ ") + k)
st.sidebar.write("Model: `" + agent.env("GEMINI_MODEL", agent.DEFAULT_MODEL) + "`")
st.sidebar.write("Sender: " + agent.sender_line())
if agent.env("SENDER_NAME", "Your Name") == "Your Name":
    st.sidebar.warning("Set SENDER_NAME in .env before sending emails.")

tab_run, tab_leads, tab_out, tab_report = st.tabs(
    ["▶ Run", "📋 Leads", "✉ Outreach", "📊 Report"])


# ---------------------------------------------------------------- RUN

with tab_run:
    st.header("Find and score businesses")
    c1, c2 = st.columns(2)
    industry = c1.selectbox("Industry", list(industries),
                            format_func=lambda k: industries[k].get("label", k))
    where_type = c2.radio("Where", ["Market", "City"], horizontal=True)
    if where_type == "Market" and markets:
        where = c2.selectbox("Market", list(markets),
                             format_func=lambda m: f"{m}  ({', '.join(markets[m])})")
    else:
        where = c2.text_input("City (or several, comma separated)", "Delhi")

    c3, c4, c5 = st.columns(3)
    top = c3.number_input("Leads per city", 1, 50, 5,
                          help="Gemini checks up to 2x this many per city.")
    use_web = c4.checkbox("Also search DuckDuckGo", False,
                          help="Slower; often blocked on cloud servers.")
    sheets = c5.checkbox("Export to Google Sheets", False,
                         help="Needs GOOGLE_SERVICE_ACCOUNT_FILE in .env. CSV is always written.")

    cities = agent.resolve_cities(where)
    st.caption(f"Cities: {', '.join(cities) or '-'} · about 8-10 minutes per city. "
               "No emails are sent here.")

    if st.button("▶ Run pipeline", type="primary", disabled=not cities):
        if not os.getenv("GEMINI_API_KEY"):
            st.error("GEMINI_API_KEY is missing in .env")
        else:
            log_box = st.empty()
            live = LiveLog(log_box)
            with st.spinner("Running... keep this tab open."):
                try:
                    with contextlib.redirect_stdout(live):
                        tracker = agent.run_many(industry, cities, top=int(top),
                                                 use_web=use_web, sheets=sheets)
                    st.success(f"Done: {len(tracker)} leads. Open the Leads tab.")
                except Exception as error:
                    st.error(f"Run stopped: {error}")


# ---------------------------------------------------------------- LEADS

all_runs = runs()

with tab_leads:
    st.header("Lead tracker")
    if not all_runs:
        st.info("No results yet - run the pipeline first.")
    else:
        label = st.selectbox("Results for", list(all_runs), key="leads_run")
        ind, city, folder = all_runs[label]
        report = agent.load(folder / "report.json", {})
        # Build in memory for display; the CSV is only rewritten on changes.
        tracker = agent.build_tracker(agent.load(folder / "companies.json", []),
                                      agent.load(folder / "log.json", {}))

        m = st.columns(5)
        m[0].metric("Businesses found", report.get("valid named candidates", "-"))
        m[1].metric("Duplicates removed", report.get("duplicates removed", "-"))
        m[2].metric("Leads checked", report.get("leads checked (verified + scored)", "-"))
        m[3].metric("Qualified", report.get("qualified", "-"))
        m[4].metric("Outreach-ready", report.get("outreach-ready (draft + contact)", "-"))

        if tracker.empty:
            st.warning("This run has no leads.")
        else:
            st.dataframe(
                tracker[["Rank", "Business name", "Category", "Phone", "Website",
                         "Verification status", "Lead score", "Qualification status",
                         "First channel", "Approval status", "Email status"]],
                hide_index=True, width="stretch")
            st.download_button("⬇ Download full tracker (CSV)",
                               tracker.to_csv(index=False).encode("utf-8-sig"),
                               file_name=f"tracker_{folder.name}.csv", mime="text/csv")

            st.subheader("Lead details")
            companies = agent.load(folder / "companies.json", [])
            by_name = {f"{i + 1}. {c['name']}": c for i, c in enumerate(
                sorted(companies, key=lambda c: -c.get("lead_score", 0)))}
            pick = st.selectbox("Lead", list(by_name))
            c = by_name[pick]
            a, contact = c.get("assessment", {}), c.get("contact", {})

            d1, d2, d3 = st.columns(3)
            with d1:
                st.markdown("**Business**")
                st.write(c.get("category", ""), "·", c["city"])
                st.write(c.get("address") or "_address not listed_")
                st.write(c.get("phones_all") or "_no phone_")
                if c.get("website"):
                    st.write(c["website"])
                st.markdown(f"[OpenStreetMap record]({c.get('source_url', '')})")
            with d2:
                st.markdown("**Verification**")
                st.write(c.get("verification_status", ""),
                         f"({c.get('verification_confidence', '')} confidence)")
                st.caption(c.get("verification_notes", ""))
                st.markdown(f"**Score {c.get('lead_score')}** · {c.get('qualification', '')}")
                st.json(c.get("score_breakdown", {}), expanded=False)
                st.caption(a.get("why", ""))
            with d3:
                st.markdown("**Contacts**")
                st.write("Primary:", agent.fmt_person(contact) or "-")
                st.caption(f"{contact.get('source', '')} · {contact.get('confidence', '')} confidence")
                if contact.get("note"):
                    st.warning(contact["note"])
                st.write("Backup:", agent.fmt_person(c.get("backup")) or "-")

            st.markdown("**Drafts** - edit, then save. Tick *Approved* when ready to send.")
            msg = c.get("messages") or {}
            with st.form(f"draft_{c['lead_id']}"):
                subject = st.text_input("Email subject", msg.get("subject", ""))
                body = st.text_area("Email body", msg.get("email", ""), height=180)
                linkedin = st.text_area("LinkedIn message (max 300)", msg.get("linkedin", ""),
                                        height=100, max_chars=300)
                approved = st.checkbox("Approved", c.get("approval_status") == "Approved")
                if st.form_submit_button("💾 Save drafts"):
                    agent.update_draft(ind, city, c["lead_id"], subject, body, linkedin, approved)
                    st.success("Saved.")
                    st.rerun()
            with st.expander("Follow-up drafts"):
                st.write("**Follow-up 1:**", msg.get("followup_1", "-"))
                st.write("**Follow-up 2:**", msg.get("followup_2", "-"))


# ---------------------------------------------------------------- OUTREACH

with tab_out:
    st.header("Outreach")
    st.caption("Nothing is sent without you clicking a button. Test emails go to "
               f"**{os.getenv('TEST_EMAIL') or 'TEST_EMAIL (not set)'}**.")

    if st.button("🔑 Check Gmail login (sends nothing)"):
        try:
            st.success(agent.check_email_login())
        except Exception as error:
            st.error(f"Login failed: {error}. Use a Gmail App Password.")

    if not all_runs:
        st.info("Run the pipeline first.")
    else:
        label = st.selectbox("Results for", list(all_runs), key="out_run")
        ind, city, folder = all_runs[label]
        companies = sorted(agent.load(folder / "companies.json", []),
                           key=lambda c: -c.get("lead_score", 0))
        log = agent.load(folder / "log.json", {})
        ready = [c for c in companies if (c.get("messages") or {}).get("email")]

        st.subheader("1. Test email to yourself")
        if ready:
            names = {c["name"]: c for c in ready}
            t = names[st.selectbox("Lead", list(names), key="test_pick")]
            st.caption(f"Sends this lead's draft to your own inbox, marked [TEST].")
            if st.button("Send test email"):
                try:
                    st.success("Sent to " + agent.send_one(ind, city, t["lead_id"], live=False))
                except Exception as error:
                    st.error(str(error))
        else:
            st.info("No leads with email drafts.")

        st.subheader("2. Email a prospect (live)")
        live_ready = [c for c in ready if (c.get("contact") or {}).get("email")
                      and c["lead_id"] not in log]
        if not live_ready:
            st.info("No un-contacted leads with an email address. Phone-only leads: call them.")
        else:
            names = {c["name"]: c for c in live_ready}
            p = names[st.selectbox("Lead", list(names), key="live_pick")]
            st.write("**To:**", p["contact"]["email"])
            st.write("**Subject:**", p["messages"]["subject"])
            st.text(p["messages"]["email"])
            if p.get("approval_status") != "Approved":
                st.warning("Approve this draft in the Leads tab first.")
            confirm = st.text_input("Type SEND to confirm", key="confirm_live")
            if st.button("Send to prospect", type="primary",
                         disabled=confirm.strip() != "SEND" or p.get("approval_status") != "Approved"):
                try:
                    st.success("Sent to " + agent.send_one(ind, city, p["lead_id"], live=True))
                except Exception as error:
                    st.error(str(error))

        st.subheader("3. Follow-ups")
        if st.button("Check replies and due follow-ups"):
            try:
                st.session_state["due"] = agent.due_followups(ind, city)
            except Exception as error:
                st.error(f"Reply check failed - follow-ups stopped: {error}")
        for item in st.session_state.get("due", []):
            with st.container(border=True):
                st.write(f"**{item['name']}** → {item['to']} · follow-up {item['touch'] - 1} · "
                         f"waited {item['days_waited']} day(s)")
                st.text(item["body"] or "(no draft)")
                if item["due"] and item["body"]:
                    if st.button("Send this follow-up", key="fu_" + item["lead_id"]):
                        try:
                            st.success("Sent to " + agent.send_followup(ind, city, item["lead_id"]))
                        except Exception as error:
                            st.error(str(error))
                else:
                    st.caption("Not due yet.")
        if log:
            st.subheader("Send log")
            st.dataframe(pd.DataFrame([{"Lead": r.get("name"), "To": r["to"],
                                        "Test": r.get("test"), "Touches": r["touches"],
                                        "Last": r["last"], "Replied": r["replied"]}
                                       for r in log.values()]), hide_index=True)


# ---------------------------------------------------------------- REPORT

with tab_report:
    st.header("Run report")
    if not all_runs:
        st.info("Run the pipeline first.")
    else:
        label = st.selectbox("Results for", list(all_runs), key="rep_run")
        folder = all_runs[label][2]
        report_md = folder / "report.md"
        st.markdown(report_md.read_text(encoding="utf-8") if report_md.exists() else "_No report._")
        st.caption(f"Files: {folder}")
        err_log = PROJECT / "logs" / "errors.log"
        if err_log.exists():
            with st.expander("All logged errors (logs/errors.log)"):
                rows = [json.loads(l) for l in err_log.read_text(encoding="utf-8").splitlines() if l.strip()]
                st.dataframe(pd.DataFrame(rows[-200:]), hide_index=True)
