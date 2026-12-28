from features.notifier import send_mail
from features.pipeline import Advisor, Settings
from features.report.render import money, render_dashboard
from dotenv import load_dotenv
import os

# Load environment variables from .env file
load_dotenv()

# ----------------- USER SETTINGS -----------------
# Adjust these settings to your preferences

settings = Settings(
    competition_ids=[1],                # 1 = Bundesliga, 2 = 2. Bundesliga, 3 = La Liga
    league_name="FCA Atemnot",          # Name of your league, must be exact match
    start_budget=50_000_000,            # Starting budget of your league, used to calculate the budgets of other managers
    league_start_date="2026-07-22",     # Start date of your league, used to filter activities, format: YYYY-MM-DD
)
email = os.getenv("EMAIL_USER")         # Email to send the report to, can be the same as EMAIL_USER or different

# ---------------------------------------------------


def print_report(report):
    print("\n=== Manager budgets ===")
    for m in report["managers"]:
        print(f"{m['name']:<25} {money(m['budget']):>12}  available {money(m['available']):>12}")
    for title, players in (("Market", report["market"]), ("Squad", report["squad"])):
        print(f"\n=== {title} ===")
        for p in players:
            print(f"{p['name']:<20} {p['team']:<15} {money(p['mv']):>12} {money(p['forecast'], sign=True):>12}  {p['status']}")


def main():
    # KICK_USER and KICK_PASS come from the GitHub secrets or a .env file, never from this file
    advisor = Advisor(settings, os.getenv("KICK_USER"), os.getenv("KICK_PASS"))
    report = advisor.run()

    m = report["metrics"]
    print(f"\nModel test {m['from']} to {m['to']}: average error {m['mae']:,.0f} (simple guess: {m['baseline_mae']:,.0f}), "
          f"RMSE {m['rmse']:,.0f}, direction correct {m['direction']:.1f}%")

    if os.getenv("GITHUB_ACTIONS") == "true":
        # Logs of a public repository are visible to others: no names, budgets or squads here
        print("Results are only sent by email, because these logs may be public.")
    else:
        print_report(report)
        with open("dashboard.html", "w", encoding="utf-8") as file:
            file.write(render_dashboard(report))
        print("\nOverview saved as dashboard.html")

    send_mail(report, email)

    if report["failed"]:
        raise SystemExit(f"Incomplete report, failed sections: {', '.join(report['failed'])}")


if __name__ == "__main__":
    main()
