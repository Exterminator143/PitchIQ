from collections import defaultdict
from itertools import groupby
from math import exp, log
from time import perf_counter

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.database.queries import records
from app.routes.analytics import resolve_team
from app.routes.intelligence import Scope, envelope, football_scope

router = APIRouter(prefix="/api")
MATCHES_SQL = """SELECT match_id, match_date, home_team, away_team, home_goals, away_goals
FROM matches WHERE season = ? ORDER BY match_date, match_id"""

class Score(BaseModel):
    match_id: int = Field(ge=1)
    home_goals: int = Field(ge=0, le=30, strict=True)
    away_goals: int = Field(ge=0, le=30, strict=True)

class Scenario(Scope):
    changes: list[Score] = Field(min_length=1, max_length=50)

class Prediction(Scope):
    home_team: str = Field(min_length=1, max_length=150)
    away_team: str = Field(min_length=1, max_length=150)
    training_end: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    recent_weight: float = Field(default=0, ge=0, le=1)

class Backtest(Scope):
    recent_weight: float = Field(default=0, ge=0, le=1)

def standings(matches):
    totals = defaultdict(lambda: dict(played=0, wins=0, draws=0, losses=0, goals_for=0, goals_against=0, points=0))
    for row in matches:
        h, a = row["home_goals"], row["away_goals"]
        for team, scored, conceded in ((row["home_team"], h, a), (row["away_team"], a, h)):
            table = totals[team]
            win, draw = scored > conceded, scored == conceded
            table["played"] += 1
            table["wins"] += win
            table["draws"] += draw
            table["losses"] += scored < conceded
            table["points"] += 3 * win + draw
            table["goals_for"] += scored
            table["goals_against"] += conceded
    key = lambda team: (totals[team]["points"], totals[team]["goals_for"] - totals[team]["goals_against"], totals[team]["goals_for"])
    result = {}
    position = 0
    for rank, (score, group) in enumerate(groupby(sorted(totals, key=lambda name: (*(-v for v in key(name)), name)), key=key)):
        group = list(group)
        for team in group:
            result[team] = {**totals[team], "goal_difference": score[1], "position": position + 1, "tied": len(group) > 1}
        position += len(group)
    return result

@router.get("/scenarios/fixtures")
def fixtures(dataset_id: str = "epl-2324", season: str | None = None, competition: str | None = None):
    with football_scope(Scope(dataset_id=dataset_id, season=season, competition=competition)) as (con, season, _):
        return {"season": season, "fixtures": records(con, MATCHES_SQL, [season])}

@router.post("/scenarios/simulate")
def simulate(request: Scenario):
    start = perf_counter()
    with football_scope(request) as (con, season, info):
        fixtures = records(con, MATCHES_SQL, [season])
    changes = {change.match_id: change for change in request.changes}
    if len(changes) != len(request.changes):
        raise HTTPException(422, "Each fixture can be edited only once.")
    if changes.keys() - {row["match_id"] for row in fixtures}:
        raise HTTPException(422, "A selected fixture does not belong to this season.")
    simulated, modified = [], []
    for match in fixtures:
        change = changes.get(match["match_id"])
        if change:
            patched = {**match, "home_goals": change.home_goals, "away_goals": change.away_goals}
            modified.append({**match, "simulated_home_goals": change.home_goals, "simulated_away_goals": change.away_goals})
        else:
            patched = match
        simulated.append(patched)
    before, after = standings(fixtures), standings(simulated)
    rows = []
    for team, current in after.items():
        previous = before[team]
        rows.append({"team": team, "original_position": previous["position"], "simulated_position": current["position"],
                     "position_gain": previous["position"] - current["position"],
                     "original_points": previous["points"], "simulated_points": current["points"],
                     "goal_difference_change": current["goal_difference"] - previous["goal_difference"],
                     "wins": current["wins"], "draws": current["draws"], "losses": current["losses"],
                     "goals_for": current["goals_for"], "goals_against": current["goals_against"],
                     "tied": current["tied"]})
    return envelope(start, "simulation", "Hypothetical standings", info, season, rows,
                    [{"sql": MATCHES_SQL, "parameters": [season]}],
                    "Recompute each side from in-memory score copies. A win earns three points and a draw earns one. Sort on points, goal difference and goals scored; disclose unresolved ties.",
                    summary=f"Recalculated standings for {len(modified)} selected fixtures. Original scores remain the recorded evidence.",
                    tables={"Modified fixtures": modified}, filters=request.model_dump(),
                    chart={"type": "bar", "title": "Recorded and simulated points", "x_key": "team",
                           "y_keys": ["original_points", "simulated_points"]},
                    sample_size=len(fixtures), limitations=["Hypothetical scores do not change other fixtures. Exact ties may need further competition rules."])

def distribution(rate):
    mass = [exp(-rate)]
    while 1 - sum(mass) > 1e-10:
        mass.append(mass[-1] * rate / len(mass))
    total = sum(mass)
    return [probability / total for probability in mass]

def predict(fixtures, home, away, recent_weight):
    home_rows = [row for row in fixtures if row["home_team"] == home]
    away_rows = [row for row in fixtures if row["away_team"] == away]
    if min(len(fixtures), len(home_rows), len(away_rows)) < 3:
        return None
    league_home = sum(row["home_goals"] for row in fixtures) / len(fixtures)
    league_away = sum(row["away_goals"] for row in fixtures) / len(fixtures)
    if min(league_home, league_away) <= 0:
        return None
    def strength(rows, goals_key, prior):
        weights = [1 + recent_weight * i / max(1, len(rows) - 1) for i in range(len(rows))]
        base = (sum(row[goals_key] * w for row, w in zip(rows, weights)) + 5 * prior) / (sum(weights) + 5)
        return base / prior

    home_attack = strength(home_rows, "home_goals", league_home)
    away_defence = strength(away_rows, "home_goals", league_home)
    away_attack = strength(away_rows, "away_goals", league_away)
    home_defence = strength(home_rows, "away_goals", league_away)
    home_rate, away_rate = (min(15.0, league_home * home_attack * away_defence),
                            min(15.0, league_away * away_attack * home_defence))
    home_dist, away_dist = distribution(home_rate), distribution(away_rate)
    matrix, totals = [], defaultdict(float)
    outcome = {"Home win": 0.0, "Draw": 0.0, "Away win": 0.0}
    for h, hp in enumerate(home_dist):
        for a, ap in enumerate(away_dist):
            p = hp * ap
            outcome["Home win" if h > a else "Draw" if h == a else "Away win"] += p
            matrix.append({"home_goals": h, "away_goals": a, "probability": p})
            totals[h + a] += p
    return {"probabilities": outcome, "scorelines": matrix,
            "totals": [{"goals": goals, "probability_pct": probability * 100} for goals, probability in sorted(totals.items())],
            "metrics": {"modelled_home_goals": home_rate, "modelled_away_goals": away_rate,
                        "both_teams_score_pct": 100 * (1 - home_dist[0]) * (1 - away_dist[0]),
                        "league_home_goals_per_match": league_home, "league_away_goals_per_match": league_away,
                        "home_venue_matches": len(home_rows), "away_venue_matches": len(away_rows),
                        "home_attack_strength": home_attack, "away_attack_strength": away_attack,
                        "home_defence_factor": home_defence, "away_defence_factor": away_defence}}

MODEL_METHOD = "Independent Poisson counts use venue-specific attack and defence ratios, league scoring means and five league-average pseudo-fixtures. Recent weights increase linearly with fixture order. The upper rate guard is 15 goals. Normalize retained distributions after the remaining tail falls below 1e-10."

@router.post("/predictions/match")
def match_prediction(request: Prediction):
    from datetime import date
    start = perf_counter()
    with football_scope(request) as (con, season, info):
        home = resolve_team(con, request.home_team, season)
        away = resolve_team(con, request.away_team, season)
        if home == away:
            raise HTTPException(422, "Choose two distinct teams.")
        fixtures = records(con, MATCHES_SQL, [season])
    if request.training_end:
        try:
            date.fromisoformat(request.training_end)
        except ValueError as exc:
            raise HTTPException(422, "Training end must be a valid date.") from exc
        fixtures = [row for row in fixtures if row["match_date"] <= request.training_end]
    prediction = predict(fixtures, home, away, request.recent_weight)
    if not prediction:
        raise HTTPException(422, "Prediction needs at least three recorded matches per selected venue and positive league scoring rates.")
    rows = [{"outcome": name, "probability_pct": value * 100} for name, value in prediction["probabilities"].items()]
    scorelines = sorted(prediction["scorelines"], key=lambda row: row["probability"], reverse=True)
    return envelope(start, "prediction", f"{home} vs {away}", info, season, rows,
                    [{"sql": MATCHES_SQL, "parameters": [season]}], MODEL_METHOD,
                    summary="Experimental model probabilities for a hypothetical fixture.",
                    metrics=prediction["metrics"], scoreline_matrix=prediction["scorelines"],
                    tables={"Most likely scorelines": [
                        {"score": f"{row['home_goals']}–{row['away_goals']}", "probability_pct": 100 * row["probability"]}
                        for row in scorelines[:8]], "Total goals distribution": prediction["totals"],
                        "Recorded meetings": [row for row in fixtures if {row["home_team"], row["away_team"]} == {home, away}],
                        "Home team recent matches": [row for row in fixtures if home in (row["home_team"], row["away_team"])][-5:][::-1],
                        "Away team recent matches": [row for row in fixtures if away in (row["home_team"], row["away_team"])][-5:][::-1]},
                    chart={"type": "bar", "title": "Outcome probability (%)", "x_key": "outcome", "y_keys": ["probability_pct"]},
                    sample_size=len(fixtures), filters=request.model_dump(),
                    limitations=["Goal expectations are model rates rather than event-based expected goals. Independence does not capture injuries or match-state effects."])

@router.post("/predictions/backtest")
def backtest(request: Backtest):
    start = perf_counter()
    with football_scope(request) as (con, season, info):
        fixtures = records(con, MATCHES_SQL, [season])
    if len(fixtures) > 600:
        raise HTTPException(422, "Backtesting is limited to 600 fixtures in one season.")
    prior, evaluated = [], []
    for day, group in groupby(fixtures, key=lambda row: row["match_date"]):
        same_day = list(group)
        for row in same_day:
            result = predict(prior, row["home_team"], row["away_team"], request.recent_weight)
            if not result:
                continue
            h, a = row["home_goals"], row["away_goals"]
            actual = "Home win" if h > a else "Draw" if h == a else "Away win"
            probabilities = result["probabilities"]
            baseline = {name: (1 + sum(
                ("Home win" if old["home_goals"] > old["away_goals"] else "Draw" if old["home_goals"] == old["away_goals"] else "Away win") == name
                for old in prior)) / (len(prior) + 3) for name in probabilities}
            def losses(values):
                return (sum((p - (name == actual)) ** 2 for name, p in values.items()),
                        -log(max(1e-12, values[actual])), int(max(values, key=values.get) == actual))
            evaluated.append((losses(probabilities), losses(baseline)))
        prior.extend(same_day)
    if not evaluated:
        raise HTTPException(422, "No fixtures have enough strictly earlier training matches.")
    rows = [{"model": label, **{key: sum(result[i][j] for result in evaluated) / len(evaluated)
             for j, key in enumerate(("brier", "log_loss", "accuracy"))}}
            for i, label in enumerate(("Independent Poisson", "Prior-season-to-date outcome frequency"))]
    return envelope(start, "backtest", "Chronological model evaluation", info, season, rows,
                    [{"sql": MATCHES_SQL, "parameters": [season]}],
                    "Train using strictly earlier fixture dates only, excluding all same-day games. Compare with a smoothed earlier-fixture frequency baseline.",
                    summary=f"Evaluated {len(evaluated)} of {len(fixtures)} matches.",
                    sample_size=len(evaluated), filters=request.model_dump(), limitations=["Early fixtures without minimum venue samples are excluded."])

