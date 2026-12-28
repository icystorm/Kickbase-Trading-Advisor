from datetime import datetime, timedelta
from email.message import EmailMessage
from zoneinfo import ZoneInfo
import os
import smtplib

from features.report.render import money, render_dashboard, render_email


def build_message(report, sender, recipient, now=None):
    """Email with the summary as HTML and the full interactive page attached."""

    # The report sent in the evening is about the next day
    now = now or datetime.now(ZoneInfo("Europe/Berlin"))
    date = now + timedelta(days=1) if now.hour >= 22 else now

    tips = [p for p in report["market"] if p["tip"]]
    msg = EmailMessage()
    msg["Subject"] = (
        f"Kickbase {date:%d.%m.}: Kader {money(report['squad_forecast'], sign=True)}, "
        f"{len(tips)} {'Kauftipp' if len(tips) == 1 else 'Kauftipps'}"
    )
    msg["From"] = sender
    msg["To"] = recipient

    lines = ["Kauftipps:"] + [f"- {p['name']} ({p['team']}): {money(p['forecast'], sign=True)}" for p in tips[:10]]
    lines += ["", "Dein Kader:"] + [f"- {p['name']}: {money(p['forecast'], sign=True)}" for p in report["squad"]]
    msg.set_content("\n".join(lines))
    msg.add_alternative(render_email(report), subtype="html")
    msg.add_attachment(render_dashboard(report), subtype="html", filename=f"kickbase-{date:%Y-%m-%d}.html")
    return msg


def send_mail(report, email):
    """Send the report via Gmail."""

    address, password = os.getenv("EMAIL_USER"), os.getenv("EMAIL_PASS")
    if not (email and address and password):
        print("\nNo email credentials provided, skipping email.")
        return False

    with smtplib.SMTP("smtp.gmail.com", 587, timeout=60) as smtp:
        smtp.starttls()
        smtp.login(address, password)
        smtp.send_message(build_message(report, address, email))

    print("\nEmail sent successfully!")
    return True
