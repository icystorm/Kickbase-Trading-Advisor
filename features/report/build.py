"""Turns the data frames into one plain dictionary that dashboard and email share."""
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd

from features.predictions.predictions import BUY_THRESHOLD, next_market_update

HISTORY_DAYS = 30
POSITIONS = {1: "TW", 2: "ABW", 3: "MF", 4: "ANG"}


def _number(value):
    return None if value is None or pd.isna(value) else float(value)


def _text(value):
    return None if value is None or pd.isna(value) else str(value)


def _histories(player_df, player_ids):
    df = player_df[player_df["player_id"].isin(player_ids) & player_df["mv"].notna()]
    df = df.sort_values("date").groupby("player_id")["mv"].apply(lambda s: s.tail(HISTORY_DAYS).tolist())
    return df.to_dict()


def _player(row, history):
    mv, forecast = float(row["mv"]), float(row["predicted_mv_target"])
    code = _number(row.get("availability_code"))
    player = {
        "id": str(row["player_id"]),
        "first_name": _text(row["first_name"]) or "",
        "name": _text(row["last_name"]) or _text(row["first_name"]) or "?",
        "team": _text(row["team_name"]) or "",
        "position": POSITIONS.get(int(row["position"]) if pd.notna(row["position"]) else 0, "?"),
        "mv": mv,
        "yesterday": _number(row["mv_change_1d"]) or 0.0,
        "week": _number(row["mv_change_7d"]),
        "forecast": forecast,
        "forecast_pct": forecast / mv * 100,
        "points": _number(row["p"]),
        "days_to_next": _number(row["days_to_next"]),
        "start_level": _number(row.get("s_11_prob")),
        "status": row["availability_status"],
        "note": _text(row.get("availability_note")),
        # fit: nothing reported, out: reported problem, unknown: no data
        "health": "unknown" if code is None else ("fit" if code == 0 else "out"),
        "history": history.get(row["player_id"], []),
    }
    return player


def build_report(managers, market, squad, player_df, metrics, failed=(), now=None):
    now = now or datetime.now(ZoneInfo("Europe/Berlin"))
    ids = set()
    for df in (market, squad):
        if df is not None:
            ids |= set(df["player_id"])
    history = _histories(player_df, ids)

    squad_players = []
    if squad is not None:
        for _, row in squad.iterrows():
            squad_players.append({
                **_player(row, history),
                "profit": _number(row.get("mvgl")),
                "average_points": _number(row.get("ap")),
            })
    own_ids = {p["id"] for p in squad_players}

    market_players = []
    if market is not None:
        for _, row in market.iterrows():
            price = _number(row["listing_price"])
            expires = row["expires_at"]
            player = _player(row, history)
            player.update({
                "price": price,
                "premium_pct": (price / player["mv"] - 1) * 100 if price else None,
                "seller": _text(row["seller"]),
                "expires_at": expires.isoformat() if isinstance(expires, datetime) and pd.notna(expires) else None,
                "ends_before_update": bool(row["ends_before_update"]),
                "own": player["id"] in own_ids,
            })
            player["tip"] = (
                not player["own"] and player["forecast"] > BUY_THRESHOLD and player["health"] != "out"
            )
            market_players.append(player)

    manager_rows = []
    if managers is not None:
        for _, row in managers.iterrows():
            manager_rows.append({
                "name": str(row["User"]), "own": bool(row["Own"]), "points": int(row["Points"]),
                "budget": float(row["Budget"]), "team_value": _number(row["Team Value"]),
                "available": float(row["Available Budget"]),
            })
    own = next((m for m in manager_rows if m["own"]), None)

    dates = pd.to_datetime(player_df.loc[player_df["mv"].notna(), "date"])
    return {
        "generated_at": now.isoformat(),
        "data_date": dates.max().date().isoformat(),
        "next_update": next_market_update(now).isoformat(),
        "failed": list(failed),
        "metrics": metrics,
        "own": own,
        "squad_value": sum(p["mv"] for p in squad_players),
        "squad_forecast": sum(p["forecast"] for p in squad_players),
        "squad_yesterday": sum(p["yesterday"] for p in squad_players),
        "market": market_players,
        "squad": squad_players,
        "managers": manager_rows,
    }
