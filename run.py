"""Human Archive BD agent - command line.

  python run.py --industry "Repair and Servicing" --city "Delhi NCR" --count 50
  python run.py send      --industry ... --city ... [--limit 5] [--live]
  python run.py linkedin  --industry ... --city ... [--limit 1] [--live]
  python run.py followups [--live]
  python run.py check
  python run.py list-industries

TEST MODE IS THE DEFAULT: emails go to TEST_EMAIL and DMs to
TEST_LINKEDIN_URL. --live also needs LIVE_SENDING_ENABLED=true in .env and
typing SEND to confirm.
"""

import argparse
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from ha_agent import config


def confirm_live(args, what):
    if not args.live:
        return False
    if not config.is_live_allowed():
        sys.exit("Live sending is disabled. Set LIVE_SENDING_ENABLED=true in .env first.")
    ans = input(f"LIVE MODE: this will {what} REAL businesses. Type SEND to continue: ")
    if ans.strip() != "SEND":
        sys.exit("Cancelled.")
    return True


def run_path_for(args):
    key, _ = config.resolve_industry(args.industry)
    path = config.run_dir(key, args.city)
    if not (path / "companies.json").exists():
        sys.exit(f"No leads yet for {args.industry} / {args.city}. Run the pipeline first.")
    return path


def cmd_check(_):
    from ha_agent import llm, search, sending
    ok = lambda b: "OK " if b else "-- "
    print(ok(config.env("GEMINI_API_KEY")) + "GEMINI_API_KEY")
    if config.env("GEMINI_API_KEY"):
        try:
            models = llm.list_models()
            m = config.env("GEMINI_MODEL", llm.DEFAULT_MODEL)
            print(ok(m in models) + f"Gemini model '{m}' " + ("available" if m in models else
                  f"NOT available. Try one of: {', '.join(x for x in models if 'flash' in x)[:300]}"))
        except Exception as e:
            print(f"!! Gemini: {e}")
    print(ok(config.env("HUNTER_API_KEY")) + "HUNTER_API_KEY (contacts)")
    print(ok(config.env("GOOGLE_MAPS_API_KEY")) + "GOOGLE_MAPS_API_KEY (Google Places discovery/verification)")
    print(ok(search.available()) + f"Web search provider: {search.provider()}")
    try:
        print("OK " + sending.check_login())
    except Exception as e:
        print(f"!! Gmail: {e}")
    print(ok(config.env("TEST_EMAIL")) + f"TEST_EMAIL = {config.env('TEST_EMAIL')}")
    print(ok(config.env("TEST_LINKEDIN_URL")) + "TEST_LINKEDIN_URL")
    try:
        import playwright  # noqa: F401
        print("OK Playwright installed (LinkedIn)")
    except ImportError:
        print("-- Playwright not installed (LinkedIn): pip install playwright && python -m playwright install chromium")
    print(ok(__import__("os").path.isfile(config.env_path("GOOGLE_SERVICE_ACCOUNT_FILE", "keys/google-service-account.json")) and config.env("GOOGLE_SHEET_ID"))
          + "Google Sheets (optional; CSV is always written)")
    print(("!! LIVE SENDING ENABLED" if config.is_live_allowed() else "OK Test mode (live sending disabled)"))


def main():
    p = argparse.ArgumentParser(description="Human Archive BD agent")
    p.add_argument("command", nargs="?", default="run",
                   choices=["run", "send", "linkedin", "followups", "check", "list-industries"])
    p.add_argument("--industry", default="Repair and Servicing")
    p.add_argument("--city", default="Delhi NCR", help='market ("Delhi NCR", "Hyderabad") or cities "Pune, Mumbai"')
    p.add_argument("--count", type=int, default=50)
    p.add_argument("--country", default="India")
    p.add_argument("--no-web", action="store_true", help="skip web-search discovery")
    p.add_argument("--no-places", action="store_true", help="skip Google Places even if a key is set")
    p.add_argument("--sheets", action="store_true", help="also upload to Google Sheets")
    p.add_argument("--fresh", action="store_true", help="ignore cached checks from earlier runs")
    p.add_argument("--live", action="store_true", help="send to REAL businesses (off by default)")
    p.add_argument("--limit", type=int, default=None)
    args = p.parse_args()

    if args.command == "list-industries":
        for k, c in config.industries().items():
            print(f'{c.get("label", k):35} (key: {k})')
        print("\nMarkets:", ", ".join(f'{m.get("label", k)} = {", ".join(m.get("cities", []))}'
                                      for k, m in config.markets().items()))
    elif args.command == "check":
        cmd_check(args)
    elif args.command == "run":
        from ha_agent.pipeline import run
        run(args.industry, args.city, args.count, use_web=not args.no_web,
            use_places=not args.no_places, to_sheets=args.sheets, country=args.country, fresh=args.fresh)
    elif args.command == "send":
        from ha_agent.sending import send_emails
        live = confirm_live(args, "EMAIL")
        send_emails(run_path_for(args), live=live, limit=args.limit or 5)
    elif args.command == "linkedin":
        from ha_agent.linkedin import send_dms
        live = confirm_live(args, "send LinkedIn DMs to")
        send_dms(run_path_for(args), live=live, limit=args.limit or 1)
    elif args.command == "followups":
        from ha_agent.followups import process_followups
        process_followups(live=confirm_live(args, "send follow-ups to"))


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    main()
