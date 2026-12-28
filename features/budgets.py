from kickbase_api.user import get_budget, get_username
from kickbase_api.league import (
    get_league_activities,
    get_league_ranking
)
from kickbase_api.manager import (
    get_managers,
    get_manager_info,
)
from kickbase_api.others import get_achievement_reward
import pandas as pd

def calc_manager_budgets(token, league_id, league_start_date, start_budget):
    """Calculate manager budgets based on activities, bonuses, and team performance."""

    try:
        activities, login_bonus, achievement_bonus = get_league_activities(token, league_id, league_start_date)
    except Exception as e:
        raise RuntimeError(f"Failed to fetch activities: {e}")

    # Fixed columns, so a league without any transfer yet does not break the calculation
    activities_df = pd.DataFrame(activities, columns=["byr", "slr", "pi", "pn", "tid", "trp"])

    # Bonuses
    total_login_bonus = sum(entry.get("data", {}).get("bn", 0) for entry in login_bonus)

    total_achievement_bonus = 0
    unknown_achievement_count = 0
    for item in achievement_bonus:
        try:
            a_id = item.get("data", {}).get("t")
            if a_id is None:
                continue
            amount, reward = get_achievement_reward(token, league_id, a_id)
            if amount is None or reward is None:
                unknown_achievement_count += 1
                continue
            # Each feed entry is one payout of 'reward'. 'amount' is how often this
            # achievement was reached in total, so multiplying by it counted payouts repeatedly.
            total_achievement_bonus += reward
        except Exception as e:
            print(f"Warning: Failed to process one achievement bonus: {type(e).__name__}")

    if unknown_achievement_count:
        print(f"Warning: {unknown_achievement_count} achievement events have no Euro reward in the API; excluded from budget estimates.")

    # Manager performances
    try:
        managers = get_managers(token, league_id)
    except Exception as e:
        raise RuntimeError(f"Failed to fetch managers: {e}")

    # Current-season points come from the league ranking (sp), so no hard-coded season ID is needed
    ranking = get_league_ranking(token, league_id)
    ranking_points = dict(ranking)
    performances = []
    for manager_name, manager_id in managers:
        try:
            team_value = get_manager_info(token, league_id, manager_id).get("tv", 0)
        except Exception as e:
            print(f"Warning: Team value missing for one manager: {type(e).__name__}")
            team_value = None
        performances.append({
            "name": manager_name,
            "Points": ranking_points.get(manager_name) or 0,
            "Team Value": team_value,
        })

    perf_df = pd.DataFrame(performances, columns=["name", "Points", "Team Value"])
    perf_df["point_bonus"] = perf_df["Points"] * 1000

    # Initial budgets from activities
    # Every current manager gets a row, also those who have not traded yet
    traders = set(activities_df["byr"].dropna()) | set(activities_df["slr"].dropna())
    budgets = {user: start_budget for user in traders | set(perf_df["name"])}

    for _, row in activities_df.iterrows():
        byr, slr, trp = row.get("byr"), row.get("slr"), row.get("trp", 0)
        try:
            if pd.isna(byr) and pd.notna(slr):
                budgets[slr] += trp
            elif pd.isna(slr) and pd.notna(byr):
                budgets[byr] -= trp
            elif pd.notna(byr) and pd.notna(slr):
                budgets[byr] -= trp
                budgets[slr] += trp
        except KeyError:
            print("Warning: Skipping invalid activity row")

    budget_df = pd.DataFrame(list(budgets.items()), columns=["User", "Budget"])

    # Merge performance bonuses; managers who left the league are dropped here
    budget_df = budget_df.merge(perf_df, left_on="User", right_on="name", how="inner").drop(columns=["name"])

    budget_df["Budget"] = budget_df["Budget"] + budget_df["point_bonus"].fillna(0)
    budget_df.drop(columns=["point_bonus"], inplace=True, errors="ignore")

    # add total login bonus equally to everyone (100% estimation, if the user logged in every day)
    budget_df["Budget"] += total_login_bonus

    # Ensure consistent float format
    budget_df["Budget"] = budget_df["Budget"].astype(float)

    # add total achievement bonus based on anchor value and current ranking (estimation approach)
    own_username = get_username(token)
    for user in budget_df["User"]:
        achievement_bonus = calc_achievement_bonus_by_points(ranking, own_username, user, total_achievement_bonus)
        budget_df.loc[budget_df["User"] == user, "Budget"] += achievement_bonus

    # Sync with own actual budget
    try:
        own_budget = get_budget(token, league_id)
        mask = budget_df["User"] == own_username
        if not budget_df.loc[mask, "Budget"].eq(own_budget).all():
            budget_df.loc[mask, "Budget"] = own_budget
    except Exception as e:
        print(f"Warning: Could not sync own budget: {type(e).__name__}")

    # TODO check if this also applies if the user has positiv budget, currently only tested with negative budget
    budget_df["Max Negative"] = (budget_df["Team Value"].fillna(0) + budget_df["Budget"]) * -0.33

    # Calculate available budget
    budget_df["Available Budget"] = (budget_df["Max Negative"].fillna(0) - budget_df["Budget"]) * -1

    budget_df["Own"] = budget_df["User"] == own_username

    # Sort by available budget descending
    budget_df.sort_values("Available Budget", ascending=False, inplace=True, ignore_index=True)

    return budget_df

def calc_achievement_bonus_by_points(ranking, anchor_user, username, anchor_achievement_bonus):
    """Estimate achievement bonus for a user based on their total points compared to anchor user."""

    ranking_df = pd.DataFrame(ranking, columns=["Name", "Total Points"])

    # Total number of users
    num_users = len(ranking_df)
    if num_users == 0:
        return 0

    # Get anchor user's points
    anchor_row = ranking_df[ranking_df["Name"] == anchor_user]
    if anchor_row.empty:
        return 0
    anchor_points = anchor_row["Total Points"].values[0]

    # If the user is the anchor, return exactly the anchor achievement bonus
    if username == anchor_user:
        return anchor_achievement_bonus

    # Get target user's points
    user_row = ranking_df[ranking_df["Name"] == username]
    if user_row.empty:
        return 0
    user_points = user_row["Total Points"].values[0]

    # Calculate bonus scaling based on points ratio
    if anchor_points == 0:
        scale = 1.0
    else:
        scale = user_points / anchor_points

    estimated_bonus = anchor_achievement_bonus * scale
    return estimated_bonus

def calc_achievement_bonus_by_rank(token, league_id, username, anchor_achievement_bonus):
    """Estimate achievement bonus for a user based on their ranking."""
    """Currently not used, kept for reference."""

    ranking = get_league_ranking(token, league_id)
    ranking_df = pd.DataFrame(ranking, columns=["Name", "Total Points"])

    # Total number of users
    num_users = len(ranking_df)
    if num_users == 0:
        return 0

    # Get anchor user's name and rank
    anchor_user = get_username(token)
    anchor_row = ranking_df[ranking_df["Name"] == anchor_user]
    if anchor_row.empty:
        return 0
    anchor_rank = anchor_row.index[0] + 1

    # If the user is the anchor, return exactly the anchor achievement bonus
    if username == anchor_user:
        return anchor_achievement_bonus

    # Get target user's rank and points
    user_row = ranking_df[ranking_df["Name"] == username]
    if user_row.empty:
        return 0
    user_rank = user_row.index[0] + 1

    # Calculate bonus scaling based on rank difference
    # If user is ranked lower (higher number): scale down
    # If user is ranked higher (lower number): scale up
    rank_diff = anchor_rank - user_rank
    scale = 1.0 + (rank_diff * 0.1)

    # Calculate estimated achievement bonus
    estimated_bonus = anchor_achievement_bonus * scale
    return estimated_bonus