"""Step 7 - Outreach writing: a plain-language email (~5 lines + subject),
a LinkedIn DM (~5 lines) and two follow-ups per business. No links in the
first email (spam filters); only facts from earlier steps are used."""

from .config import env
from .llm import ask_json
from . import utils as u

DRAFT_SYS = """
Write outreach for Human Archive.

Offer (explain simply): Human Archive records first-person video of skilled
hands-on work to train AI and robots. We visit for 1-2 days, workers wear a
small cap camera while doing their normal jobs, the business runs as usual,
and the business is paid for the hours we record.

Rules: plain language, no hype, no links, no invented facts. Mention the
business's specific work using ONLY the facts given. Ask for a 15-minute call.
Do not add a signature (added automatically).

Reply with JSON only:
{
 "subject": "short, specific",
 "email": "about 5 short lines",
 "linkedin": "about 5 short lines, under 600 characters",
 "followup_1": "2-3 lines, new angle (e.g. no disruption, paid per hour)",
 "followup_2": "1-2 lines, polite last note"
}
"""


def sender_line():
    return f"{env('SENDER_NAME', 'Your Name')}, {env('SENDER_TITLE', 'Partnerships, Human Archive')}"


def draft(company):
    a, contact = company["assessment"], company.get("contact", {})
    facts = (
        f"Recipient first name: {u.first_name(contact.get('name')) or 'there'}\n"
        f"Business: {company['name']} ({a.get('business_type', '')})\n"
        f"City: {company['city']}; sites: {company['sites']}\n"
        f"Their work: {', '.join(a.get('services', [])) or a.get('business_type', '')}\n"
        f"Tasks we would film: {', '.join(a.get('tasks', []))}\n"
        f"Sender: {sender_line()}"
    )
    m = ask_json(DRAFT_SYS, facts)
    company["messages"] = {
        "subject": u.strip_links(m.get("subject")),
        "email": u.strip_links(m.get("email")),
        "linkedin": u.strip_links(m.get("linkedin") or m.get("dm"))[:600],
        "followup_1": u.strip_links(m.get("followup_1")),
        "followup_2": u.strip_links(m.get("followup_2")),
    }
    company["approval_status"] = "Pending review"
    return company
