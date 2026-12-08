"""Derive provider-scoped analytical tables without inferring unverified minutes."""

import pandas as pd

def related_tables(tables, frames):
    events, lineups, shots = (tables[key] for key in ("events", "lineups", "shots"))
    if events["event_id"].isna().any() or events["event_id"].duplicated().any():
        raise ValueError("Duplicate or missing StatsBomb event ID.")
    if lineups.duplicated(["match_id", "team_id", "player_id"]).any():
        raise ValueError("Duplicate StatsBomb lineup player.")
    for frame in (events, pd.DataFrame(frames)):
        for axis, limit in (("x", 120), ("y", 80), ("end_x", 120), ("end_y", 80)):
            if axis in frame:
                values = frame[axis].dropna()
                if not values.between(-240, 360).all():
                    raise ValueError(f"Invalid StatsBomb coordinate: {axis}.")
                frame[f"{axis}_outside_pitch"] = frame[axis].notna() & ~frame[axis].between(0, limit)
    result = {"players": lineups[["player_id", "player_name", "nationality"]].drop_duplicates("player_id"),
              "teams": lineups[["team_id", "team"]].drop_duplicates("team_id"),
              "competitions": tables["event_matches"][["competition_id", "competition"]].drop_duplicates(),
              "seasons": tables["event_matches"][["competition_id", "season_id", "season"]].drop_duplicates(),
              "passes": events.loc[events.event_type == "Pass"].copy(),
              "carries": events.loc[events.event_type == "Carry"].copy(),
              "defensive_actions": events.loc[events.event_type.isin(["Block", "Clearance", "Duel", "Interception", "Pressure", "Ball Recovery"])].copy()}
    # Exclude penalty shootout events from match-time totals.
    acting = events.loc[events.period.lt(5) & events.player_id.notna()].copy()
    acting["completed_pass"] = acting.event_type.eq("Pass") & acting.outcome.isna()
    acting["attempted_pass"] = acting.event_type.eq("Pass")
    acting["assist"] = acting.goal_assist.eq(True)
    keys = ["match_id", "team_id", "player_id"]
    stats = acting.groupby(keys).agg(passes=("attempted_pass", "sum"), completed_passes=("completed_pass", "sum"),
                                      assists=("assist", "sum")).reset_index()
    attempts = shots.loc[shots.period.lt(5) & shots.player_id.notna()].copy()
    attempts["goal"] = attempts.outcome.eq("Goal")
    shot_stats = attempts.groupby(keys).agg(shots=("shot_id", "size"), goals=("goal", "sum"),
                                             xg=("xg", lambda series: series.sum(min_count=1))).reset_index()
    match = lineups.loc[lineups.appeared, [*keys, "team", "player_name"]].merge(stats, how="left", on=keys).merge(shot_stats, how="left", on=keys)
    for field in ("passes", "completed_passes", "assists", "shots", "goals"):
        match[field] = match[field].fillna(0).astype("int64")
    match["minutes"] = pd.Series(pd.NA, index=match.index, dtype="Float64")
    result["player_match_stats"] = match
    if frames:
        result["event_freeze_frames"] = pd.DataFrame(frames)
    return result
