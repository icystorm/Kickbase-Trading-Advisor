"""Web server for the Home Assistant app: shows the overview and refreshes it on demand."""
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import os
import threading
import time
import traceback

from flask import Flask, abort, jsonify, render_template_string, request
from waitress import serve
import requests

from features.pipeline import Advisor, Settings
from features.report.render import render_dashboard

BERLIN = ZoneInfo("Europe/Berlin")
DATA = Path(os.getenv("KICK_DATA", "/data"))
REPORT_FILE = DATA / "report.json"
INGRESS_PROXY = "172.30.32.2"    # the only address Home Assistant lets users in from

WAITING_PAGE = """<!DOCTYPE html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>KickAdvisor</title><style>body{background:#171a23;color:#f3f5f9;font:17px/1.5 system-ui,sans-serif;max-width:34em;margin:18vh auto;padding:0 20px}
button{background:#ff5a1f;color:#1b0b04;border:0;border-radius:10px;font:700 17px system-ui;min-height:46px;padding:0 18px}</style>
<h1>KickAdvisor</h1><p id="s" role="status">{{ text }}</p><button id="b" {{ 'hidden' if running }}>Noch einmal versuchen</button>
<script>const s=document.getElementById('s'),b=document.getElementById('b');
async function poll(){try{const r=await(await fetch('api/status',{cache:'no-store'})).json();if(r.generated_at)return location.reload();
s.textContent=r.running?r.step:r.error||'Noch keine Daten.';b.hidden=r.running}catch{s.textContent='KickAdvisor antwortet nicht.'}setTimeout(poll,2000)}
b.onclick=async()=>{b.hidden=true;await fetch('api/refresh',{method:'POST'})};poll()</script></html>"""


def explain(error):
    """Error text for the page: what happened and what to do."""
    if isinstance(error, requests.HTTPError) and error.response is not None:
        if error.response.status_code in (401, 403):
            return "Kickbase hat die Anmeldung abgelehnt. Prüfe E-Mail und Passwort in der Konfiguration der App."
        return f"Kickbase meldet einen Fehler ({error.response.status_code}). Versuche es später noch einmal."
    if isinstance(error, requests.RequestException):
        return "Kickbase ist nicht erreichbar. Prüfe die Internetverbindung und versuche es noch einmal."
    if isinstance(error, RuntimeError):
        return str(error)
    return f"Die Aktualisierung ist fehlgeschlagen ({type(error).__name__}). Details stehen im Protokoll der App."


class Runner:
    """Runs one refresh at a time in the background."""

    def __init__(self, advisor):
        self.advisor = advisor
        self.lock = threading.Lock()
        self.running = False
        self.step = ""
        self.error = None
        self.report = None
        try:
            self.report = json.loads(REPORT_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass

    def start(self):
        with self.lock:
            if self.running:
                return
            self.running, self.error, self.step = True, None, "Aktualisierung startet."
        threading.Thread(target=self._work, daemon=True).start()

    def _progress(self, text):
        self.step = text
        print(text, flush=True)

    def _work(self):
        try:
            if not (self.advisor.username and self.advisor.password):
                raise RuntimeError("Trage in der Konfiguration der App deine Kickbase-E-Mail und dein Passwort ein und starte sie neu.")
            report = self.advisor.run(self._progress)
            temporary = REPORT_FILE.with_suffix(".tmp")
            temporary.write_text(json.dumps(report), encoding="utf-8")
            temporary.replace(REPORT_FILE)
            self.report = report
            self._progress("Fertig.")
        except Exception as e:
            traceback.print_exc()
            self.error = explain(e)
        finally:
            self.running = False


def nightly(runner):
    """Refresh every day at 22:20, right after the new market values."""
    while True:
        now = datetime.now(BERLIN)
        due = now.replace(hour=22, minute=20, second=0, microsecond=0)
        if due <= now:
            due += timedelta(days=1)
        time.sleep((due.timestamp() - now.timestamp()) + 1)
        runner.start()


def create_app(runner):
    app = Flask(__name__)

    @app.before_request
    def only_home_assistant():
        if os.getenv("KICK_OPEN") != "1" and request.remote_addr != INGRESS_PROXY:
            abort(403)

    @app.get("/")
    def index():
        if runner.report is None:
            return render_template_string(WAITING_PAGE, running=runner.running, text=runner.step or runner.error or "")
        return render_dashboard(runner.report, live=True), {"Cache-Control": "no-store"}

    @app.get("/api/status")
    def status():
        return jsonify(running=runner.running, step=runner.step, error=runner.error,
                       generated_at=runner.report and runner.report["generated_at"])

    @app.post("/api/refresh")
    def refresh():
        runner.start()
        return "", 202

    return app


def main():
    try:
        options = json.loads((DATA / "options.json").read_text(encoding="utf-8"))
    except OSError:
        options = {}
    settings = Settings(
        league_name=options.get("league_name", ""),
        league_start_date=options.get("league_start_date", "2026-07-22"),
        start_budget=options.get("start_budget", 50_000_000),
        competition_ids=[options.get("competition_id", 1)],
    )
    runner = Runner(Advisor(settings, options.get("kickbase_email"), options.get("kickbase_password")))
    runner.start()
    threading.Thread(target=nightly, args=(runner,), daemon=True).start()
    serve(create_app(runner), host="0.0.0.0", port=8099, threads=4)


if __name__ == "__main__":
    main()
