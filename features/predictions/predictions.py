from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd

from features.predictions.availability import get_current_availability
from kickbase_api.league import get_league_players_on_market
from kickbase_api.user import get_players_in_squad

MIN_MARKET_VALUE = 500_000
BUY_THRESHOLD = 5_000    # smaller predicted gains are noise


def next_market_update(now=None):
    """Next time Kickbase changes the market values (22:00, tomorrow's if today's has passed)."""

    now = now or datetime.now(ZoneInfo("Europe/Berlin"))
    update = now.replace(hour=22, minute=0, second=0, microsecond=0)
    return update if now < update else update + timedelta(days=1)


def live_data_predictions(today_df, model, features):
    """Predict the next market value change for the latest row of every player."""

    result = today_df.copy()
    predicted = np.round(model.predict(result[features]))
    # Market values cannot fall below the minimum
    result["predicted_mv_target"] = np.maximum(predicted, np.minimum(MIN_MARKET_VALUE - result["mv"], 0))
    return result.sort_values("predicted_mv_target", ascending=False)


def _add_availability(df, token, competition_id):
    df = df.merge(get_current_availability(token, df["player_id"], competition_id), on="player_id", how="left")
    df["availability_status"] = df["availability_status"].fillna("Unbekannt")
    return df


def join_current_squad(token, league_id, predictions_df, competition_id=1):
    """Predictions for the players in the user's squad."""

    squad_df = pd.DataFrame(get_players_in_squad(token, league_id).get("it", []))
    if squad_df.empty:
        return predictions_df.head(0).assign(s_11_prob=None, mvgl=None, ap=None, availability_status=None,
                                             availability_note=None, availability_code=None)

    for column in ("prob", "mvgl", "ap"):    # prob only exists for pro users
        if column not in squad_df.columns:
            squad_df[column] = np.nan
    squad_df = squad_df[["i", "prob", "mvgl", "ap"]].rename(columns={"i": "player_id", "prob": "s_11_prob"})
    squad_df["player_id"] = squad_df["player_id"].astype(str)

    return _add_availability(predictions_df.merge(squad_df, on="player_id"), token, competition_id)


def join_current_market(token, league_id, predictions_df, competition_id=1, now=None):
    """Predictions for all players on the transfer market, best first."""

    now = now or datetime.now(ZoneInfo("Europe/Berlin"))
    columns = ["id", "prob", "exp", "listing_price", "seller"]
    market_df = pd.DataFrame(get_league_players_on_market(token, league_id), columns=columns)
    market_df = market_df.rename(columns={"id": "player_id", "prob": "s_11_prob"})
    market_df["player_id"] = market_df["player_id"].astype(str)

    # exp contains the seconds until the offer ends
    seconds = pd.to_numeric(market_df["exp"], errors="coerce")
    market_df["expires_at"] = [now + timedelta(seconds=float(s)) if pd.notna(s) else None for s in seconds]
    # Ends before the next update: whoever buys the player gets the predicted change
    seconds_to_update = (next_market_update(now) - now).total_seconds()
    market_df["ends_before_update"] = seconds < seconds_to_update

    return _add_availability(predictions_df.merge(market_df, on="player_id"), token, competition_id)
