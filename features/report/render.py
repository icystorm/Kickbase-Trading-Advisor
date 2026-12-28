"""Renders the report as a self-contained page and as an email."""
from base64 import b64encode
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from markupsafe import Markup

HERE = Path(__file__).parent
WEEKDAYS = ["Mo.", "Di.", "Mi.", "Do.", "Fr.", "Sa.", "So."]


def money(value, sign=False):
    """12_345_678 -> 12,3 Mio.  /  182_400 -> 182 Tsd.  /  950 -> 950 €"""

    if value is None:
        return "k. A."
    size = abs(value)
    if size >= 999_500:
        text = f"{size / 1e6:.1f}".replace(".", ",") + "\u00a0Mio."
    elif size >= 1_000:
        text = f"{size / 1e3:.0f}\u00a0Tsd."
    else:
        text = f"{size:.0f}\u00a0€"
    prefix = "−" if value < 0 and round(size) else ("+" if sign and round(size) else "")
    return prefix + text


def euro(value, sign=False):
    if value is None:
        return "k. A."
    value = round(value)
    prefix = "−" if value < 0 else ("+" if sign and value > 0 else "")
    return prefix + f"{abs(value):,}".replace(",", ".") + "\u00a0€"


def percent(value, sign=True):
    if value is None:
        return "k. A."
    rounded = round(value, 1)
    prefix = "−" if rounded < 0 else ("+" if sign and rounded > 0 else "")
    return prefix + f"{abs(rounded):.1f}".replace(".", ",") + "\u00a0%"


def trend(value):
    """CSS class for a change in market value."""
    return "up" if value and value > 0 else ("down" if value and value < 0 else "flat")


def day(value):
    value = datetime.fromisoformat(value)
    return f"{WEEKDAYS[value.weekday()]} {value.day}.{value.month}."


def clock(value):
    value = datetime.fromisoformat(value)
    return f"{day(value.isoformat())} {value:%H:%M} Uhr"


def weekday(value):
    value = datetime.fromisoformat(value)
    return f"{WEEKDAYS[value.weekday()]} {value:%H:%M}\u00a0Uhr"


def sparkline(values, width=64, height=26, pad=2):
    """Market value history as an inline SVG line."""

    if len(values) < 2:
        return ""
    low, high = min(values), max(values)
    span = (high - low) or 1
    step = (width - 2 * pad) / (len(values) - 1)
    points = " ".join(
        f"{pad + i * step:.1f},{(height - pad - (v - low) / span * (height - 2 * pad)) if high > low else height / 2:.1f}"
        for i, v in enumerate(values)
    )
    return Markup(
        f'<svg viewBox="0 0 {width} {height}" class="line {trend(values[-1] - values[0])}" '
        f'preserveAspectRatio="none" aria-hidden="true"><polyline points="{points}"/></svg>'
    )


def _font_css():
    ranges = {
        "latin": "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,U+20AC,U+2122,U+2212",
        "latin-ext": "U+0100-0130,U+0132-0151,U+0154-02BA,U+1E00-1E9F,U+1EF2-1EFF",
    }
    css = ""
    for weight in (500, 700):
        for subset, unicode_range in ranges.items():
            data = b64encode((HERE / "fonts" / f"barlow-semi-condensed-{subset}-{weight}-normal.woff2").read_bytes())
            css += (
                f"@font-face{{font-family:Barlow;font-weight:{weight};font-display:swap;"
                f"src:url(data:font/woff2;base64,{data.decode()}) format('woff2');unicode-range:{unicode_range}}}\n"
            )
    return Markup(css)


env = Environment(
    loader=FileSystemLoader(HERE / "templates"), autoescape=True, trim_blocks=True, lstrip_blocks=True
)
env.filters.update(money=money, euro=euro, percent=percent, trend=trend, day=day, clock=clock, weekday=weekday)
env.globals.update(sparkline=sparkline)


def render_dashboard(report, live=False):
    """live adds the refresh button; it needs server.py behind the page."""
    return env.get_template("dashboard.html.j2").render(r=report, live=live, font_css=_font_css())


def render_email(report):
    return env.get_template("email.html.j2").render(r=report)
