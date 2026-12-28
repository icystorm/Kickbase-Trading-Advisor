from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import pandas as pd
import numpy as np

FEATURES = [
    "p", "mp", "mv", "days_to_next", "days_since",
    "mv_change_1d", "mv_change_prev", "mv_accel", "mv_trend_1d",
    "mv_change_3d", "mv_vol_3d", "mv_trend_7d",
    "market_divergence", "market_trend",
]
TARGET = "mv_target"


def expected_data_date(now=None):
    """Day of the newest market values: today once they are published (about 22:15), else yesterday."""

    now = now or datetime.now(ZoneInfo("Europe/Berlin"))
    cutoff = now.replace(hour=22, minute=15, second=0, microsecond=0)
    return (now if now >= cutoff else now - timedelta(days=1)).date()


def preprocess_player_data(df):
    """Build the features. Returns the rows to learn from and the latest row of every player."""

    # Rows from before a transfer stay in: dropping them made transferred players
    # disappear from the predictions until their first match for the new club.
    df = df.sort_values(["player_id", "date"]).copy()
    df["date"] = pd.to_datetime(df["date"])
    df["md"] = pd.to_datetime(df["md"])

    # 1. Matchdays
    by_player = df.groupby("player_id")
    df["next_md"] = by_player["md"].transform(
        lambda x: x.shift(-1).where(x.shift(-1) != x).bfill()
    )
    df["days_to_next"] = (df["next_md"] - df["date"]).dt.days
    df["days_since"] = (df["date"] - df["md"]).dt.days

    # 2. Next day market value, only where the next row really is the next day
    next_is_tomorrow = (by_player["date"].shift(-1) - df["date"]).dt.days == 1
    df["mv_target"] = (by_player["mv"].shift(-1) - df["mv"]).where(next_is_tomorrow)

    df = df[df["mv"].notna() & (df["mv"] != 0)].copy()

    # 3. Market value history of each player
    mv = df.groupby("player_id")["mv"]
    df["mv_change_1d"] = mv.diff()
    df["mv_change_prev"] = df.groupby("player_id")["mv_change_1d"].shift(1)
    df["mv_accel"] = df["mv_change_1d"] - df["mv_change_prev"]
    df["mv_trend_1d"] = mv.pct_change(fill_method=None)
    df["mv_change_3d"] = mv.diff(3)
    df["mv_vol_3d"] = mv.rolling(3).std().reset_index(0, drop=True)
    df["mv_change_7d"] = mv.diff(7)
    df["mv_trend_7d"] = mv.pct_change(periods=7, fill_method=None)
    df = df.replace([np.inf, -np.inf], np.nan)

    # 4. League-wide market context of the same day
    by_day = df.groupby("date")
    df["market_divergence"] = df["mv"] / by_day["mv"].transform("mean")
    df["market_trend"] = by_day["mv_trend_1d"].transform("mean")

    df = df.fillna({
        "p": 0, "mp": 0, "mv_change_prev": 0, "mv_accel": 0, "mv_trend_1d": 0,
        "mv_change_3d": 0, "mv_vol_3d": 0, "mv_trend_7d": 0, "market_trend": 0,
    })

    # 5. Latest row per player. Kickbase lists the newest day late for players at the
    # 500k minimum, so a fixed date would lose them; rows older than 3 days are stale.
    today_df = df.groupby("player_id").tail(1)
    today_df = today_df[today_df["date"] >= df["date"].max() - pd.Timedelta(days=3)]

    train_df = df.dropna(subset=["mv_target", "mv_change_1d"])

    return train_df, today_df


def split_data(df, test_share=0.25):
    """Split by date, so the model is always tested on days after its training data."""

    dates = df["date"].sort_values()
    split_date = dates.iloc[int(len(dates) * (1 - test_share))]
    return df[df["date"] < split_date], df[df["date"] >= split_date]
