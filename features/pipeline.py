"""The complete run: fetch data, train, predict and build the report.

Used by daily_predictions.py (GitHub Actions, local) and by server.py (Home Assistant).
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from features.budgets import calc_manager_budgets
from features.predictions.data_handler import (
    create_player_data_table,
    load_player_data_from_db,
    save_player_data_to_db,
)
from features.predictions.modeling import evaluate_model, train_model
from features.predictions.predictions import (
    join_current_market,
    join_current_squad,
    live_data_predictions,
)
from features.predictions.preprocessing import (
    FEATURES,
    TARGET,
    expected_data_date,
    preprocess_player_data,
    split_data,
)
from features.report.build import build_report
from kickbase_api.league import get_league_id
from kickbase_api.user import login

BERLIN = ZoneInfo("Europe/Berlin")


@dataclass
class Settings:
    league_name: str = ""
    league_start_date: str = "2026-07-22"
    start_budget: int = 50_000_000
    competition_ids: list = field(default_factory=lambda: [1])
    last_mv_values: int = 365
    last_pfm_values: int = 50


class Advisor:
    """Keeps the predictions between runs. They only change once a day, so a refresh
    normally just reloads market, squad and budgets and takes seconds."""

    def __init__(self, settings, username, password):
        self.settings = settings
        self.username = username
        self.password = password
        self.predictions = None
        self.player_df = None
        self.metrics = None
        self.trained_at = None

    def needs_training(self, now=None):
        if self.predictions is None:
            return True
        now = now or datetime.now(BERLIN)
        up_to_date = self.predictions["date"].max().date() >= expected_data_date(now)
        # If Kickbase is late with new values, try again, but not on every click
        return not up_to_date and now - self.trained_at > timedelta(minutes=30)

    def train(self, token, progress):
        s = self.settings
        progress("Lade Marktwerte und Spieldaten aller Spieler. Das dauert ein paar Minuten.")
        create_player_data_table()
        save_player_data_to_db(token, s.competition_ids, s.last_mv_values, s.last_pfm_values, True)
        player_df = load_player_data_from_db()

        progress("Trainiere das Prognosemodell.")
        train_df, today_df = preprocess_player_data(player_df)
        past, recent = split_data(train_df)
        self.metrics = evaluate_model(train_model(past[FEATURES], past[TARGET]), recent, FEATURES, TARGET)
        # The test is done, so the model in use may learn from the latest days as well
        model = train_model(train_df[FEATURES], train_df[TARGET])

        self.predictions = live_data_predictions(today_df, model, FEATURES)
        self.player_df = player_df
        self.trained_at = datetime.now(BERLIN)

    def run(self, progress=print):
        """Return the report as a dictionary. One failing section does not stop the others."""

        s = self.settings
        progress("Melde mich bei Kickbase an.")
        token = login(self.username, self.password)
        league_id = get_league_id(token, s.league_name)
        if league_id is None:
            raise RuntimeError("Dein Kickbase-Konto ist in keiner Liga.")

        if self.needs_training():
            self.train(token, progress)

        progress("Lade Transfermarkt, Kader und Budgets.")
        competition_id = s.competition_ids[0]
        sections = {
            "Manager": lambda: calc_manager_budgets(token, league_id, s.league_start_date, s.start_budget),
            "Markt": lambda: join_current_market(token, league_id, self.predictions, competition_id),
            "Kader": lambda: join_current_squad(token, league_id, self.predictions, competition_id),
        }
        results, failed = {}, []
        for name, load in sections.items():
            try:
                results[name] = load()
            except Exception as e:
                print(f"Warning: Section {name} failed: {type(e).__name__}")
                results[name] = None
                failed.append(name)
        if len(failed) == len(sections):
            raise RuntimeError("Kickbase hat weder Markt noch Kader noch Budgets geliefert.")

        return build_report(
            managers=results["Manager"], market=results["Markt"], squad=results["Kader"],
            player_df=self.player_df, metrics=self.metrics, failed=failed,
        )
