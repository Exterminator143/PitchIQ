from collections import defaultdict
from math import dist
import re
from statistics import mean, pstdev
from time import perf_counter
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.database.connection import dataset_path, open_readonly
from app.database.queries import metadata, records
from app.routes.intelligence import envelope

router = APIRouter(prefix="/api")
PROFILES = {
    "GK": ("saves", "clean_sheets", "goals_conceded"),
    "DEF": ("tackles", "interceptions", "clearances", "aerial_success", "passing_accuracy"),
    "MID": ("key_passes", "progressive_passes", "progressive_carries", "assists", "tackles", "interceptions"),
    "FWD": ("goals", "expected_goals", "shots", "shot_accuracy", "assists", "key_passes"),
}
FORMATIONS = {"4-3-3": (4, 3, 3), "4-2-3-1": (4, 5, 1), "4-4-2": (4, 4, 2),
              "3-5-2": (3, 5, 2), "3-4-3": (3, 4, 3)}
SQL = """SELECT * FROM player_season_stats WHERE competition = ? AND season = ? ORDER BY player_id, team LIMIT 4001"""

class PlayerScope(BaseModel):
    dataset_id: str = Field(max_length=40)
    competition: str = Field(min_length=1, max_length=200)
    season: str = Field(min_length=1, max_length=50)
    minimum_minutes: float = Field(default=450, ge=0)
    maximum_age: float | None = Field(default=None, ge=12, le=100)
    minimum_age: float | None = Field(default=None, ge=12, le=100)
    club: str | None = Field(default=None, max_length=160)
    nationality: str | None = Field(default=None, max_length=160)
    maximum_value: float | None = Field(default=None, gt=0)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    valuation_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")

class Similar(PlayerScope):
    player_id: str = Field(min_length=1, max_length=150)
    reference_team: str | None = Field(default=None, max_length=160)
    count: int = Field(default=5, ge=1, le=20)
    weights: dict[str, float] = Field(default_factory=dict, max_length=12)

class Gems(PlayerScope):
    position: Literal["GK", "DEF", "MID", "FWD"]
    metric: str | None = Field(default=None, max_length=70)
    minimum_percentile: float = Field(default=80, ge=0, le=100)

class Lineup(PlayerScope):
    formation: Literal["4-3-3", "4-2-3-1", "4-4-2", "3-5-2", "3-4-3"] = "4-3-3"
    locks: dict[str, str] = Field(default_factory=dict, max_length=11)

def player_source(dataset_id, table="player_season_stats"):
    connection = open_readonly(dataset_path(dataset_id))
    info = metadata(connection)
    if table not in info["tables"]:
        connection.close()
        raise HTTPException(422, "Upload a compatible player dataset in Data Hub.")
    return connection, info

@router.get("/players")
def players(dataset_id: str, competition: str, season: str):
    connection, info = player_source(dataset_id)
    with connection:
        rows = records(connection, SQL, [competition, season])
    if len(rows) > 4000:
        raise HTTPException(422, "Choose a narrower competition or season (4,000 player rows maximum).")
    return {"data_source": info, "rows": rows}

@router.get("/players/{player_id}")
def profile(player_id: str, dataset_id: str, competition: str, season: str):
    connection, info = player_source(dataset_id)
    with connection:
        rows = records(connection, """SELECT * FROM player_season_stats WHERE competition = ? AND season = ?
            AND player_id = ? ORDER BY minutes DESC NULLS LAST, team""", [competition, season, player_id])
    if not rows:
        raise HTTPException(404, "Player is unavailable in the selected scope.")
    return {"data_source": info, "rows": rows}

def position_groups(row):
    names = {"GK": "GK", "GOALKEEPER": "GK", "DF": "DEF", "DEF": "DEF", "DEFENDER": "DEF", "CB": "DEF",
             "LB": "DEF", "RB": "DEF", "LWB": "DEF", "RWB": "DEF", "MF": "MID", "MID": "MID", "MIDFIELDER": "MID",
             "CM": "MID", "DM": "MID", "AM": "MID", "CDM": "MID", "CAM": "MID", "LM": "MID", "RM": "MID",
             "FW": "FWD", "FWD": "FWD", "FORWARD": "FWD", "ST": "FWD", "CF": "FWD", "LW": "FWD", "RW": "FWD"}
    codes = re.split(r"[,;/|\s]+", (row.get("position") or "").upper())
    more = re.split(r"[,;/|\s]+", (row.get("secondary_positions") or "").upper())
    return list(dict.fromkeys(names[code] for code in codes + more if code in names))

def metric_value(row, key):
    value = row.get(key)
    if key in {"aerial_success", "shot_accuracy"}:
        top, bottom = ("aerial_duels_won", "aerial_duels_attempted") if key == "aerial_success" else ("shots_on_target", "shots")
        return 100 * row[top] / row[bottom] if row.get(top) is not None and row.get(bottom) else None
    if key == "passing_accuracy":
        return value
    return 90 * value / row["minutes"] if value is not None and row.get("minutes") else None

def dedupe(rows):
    by_id = {}
    for row in sorted(rows, key=lambda row: (-(row.get("minutes") or 0), row["team"])):
        by_id.setdefault(row["player_id"], row)
    return list(by_id.values())

def cohorts(request):
    if (request.maximum_value is not None) and not (request.currency and request.valuation_date):
        raise HTTPException(422, "For budget filters provide one currency and a valuation date.")
    data = players(request.dataset_id, request.competition, request.season)
    scope_rows = data["rows"]
    cohort = [row for row in scope_rows if (row.get("minutes") or 0) >= request.minimum_minutes
              and (row.get("minutes") or 0) > 0]
    if request.maximum_age is not None:
        cohort = [r for r in cohort if r.get("age") is not None and r["age"] <= request.maximum_age]
    if request.minimum_age is not None:
        cohort = [r for r in cohort if r.get("age") is not None and r["age"] >= request.minimum_age]
    if request.club:
        cohort = [r for r in cohort if r["team"] == request.club]
    if request.nationality:
        cohort = [r for r in cohort if r.get("nationality") == request.nationality]
    if request.maximum_value is not None:
        cohort = [r for r in cohort if compatible_value(r, request)]
        if not cohort:
            raise HTTPException(422, "No eligible players have valuations in the selected currency and date.")
    return data["data_source"], scope_rows, dedupe(cohort)

def compatible_value(row, request):
    return row.get("market_value") is not None and row.get("currency") == request.currency and row.get("valuation_date") == request.valuation_date

def card(row):
    return {key: row.get(key) for key in ("player_id", "player_name", "team", "position", "age", "minutes", "market_value", "currency", "valuation_date")}

def result(start, request, info, kind, title, rows, method, **fields):
    return envelope(start, kind, title, info, request.season, rows,
                    [{"sql": SQL, "parameters": [request.competition, request.season]}],
                    method, competition=request.competition, filters=request.model_dump(), **fields)

def percentile(values, value, lower=False):
    worse = sum(other > value if lower else other < value for other in values)
    tied = sum(other == value for other in values)
    return (worse + 0.5 * (tied - 1)) / (len(values) - 1) * 100 if len(values) > 1 else 50

def positions_scores(cohort, group):
    eligible = [row for row in cohort if group in position_groups(row)]
    keys = PROFILES[group]
    metrics = [{key: metric_value(row, key) for key in keys} for row in eligible]
    population = {key: [cell[key] for cell in metrics if cell[key] is not None] for key in keys}
    # Compute midrank once per recorded value rather than once per player.
    lookup = {}
    from collections import Counter
    for key, values in population.items():
        if len(values) < 3:
            continue
        counts = Counter(values)
        worse = 0
        lookup[key] = {}
        for value in sorted(counts, reverse=key == "goals_conceded"):
            lookup[key][value] = (worse + .5 * (counts[value] - 1)) / (len(values) - 1) * 100
            worse += counts[value]
    output = []
    for row, values in zip(eligible, metrics):
        ranks = {key: lookup[key][value] for key, value in values.items()
                 if value is not None and key in lookup}
        output.append((row, values, ranks))
    return output

@router.post("/scouting/similar")
def similar(request: Similar):
    start = perf_counter()
    info, source, cohort = cohorts(request)
    reference = [row for row in source if row["player_id"] == request.player_id and
                 (not request.reference_team or row["team"] == request.reference_team)]
    if len(reference) != 1:
        raise HTTPException(422, "Select one player ID and club stint in the selected competition and season.")
    reference = reference[0]
    groups = position_groups(reference)
    if not groups:
        raise HTTPException(422, "The reference player has no supported position.")
    selected = [row for row in cohort if row["player_id"] != reference["player_id"] and groups[0] in position_groups(row)
                and (request.maximum_value is None or row["market_value"] <= request.maximum_value)]
    keys = PROFILES[groups[0]]
    if any(key not in keys or not 0.25 <= value <= 4 for key, value in request.weights.items()):
        raise HTTPException(422, "Weights must refer to supported position metrics and be between 0.25 and 4.")
    raw = {key: [metric_value(row, key) for row in selected] for key in keys}
    dimensions = {}
    for key, values in raw.items():
        reference_value = metric_value(reference, key)
        recorded = [value for value in values if value is not None]
        sd = pstdev(recorded) if len(recorded) >= 2 else 0
        if reference_value is not None and sd:
            dimensions[key] = (reference_value, sd)
    rows, differences = [], {}
    for row in selected:
        available = {key: metric_value(row, key) for key in dimensions}
        common = {key: value for key, value in available.items() if value is not None}
        if len(common) < max(2, (len(dimensions) + 1) // 2):
            continue
        delta = [(value - dimensions[key][0]) / dimensions[key][1] * request.weights.get(key, 1) ** .5
                 for key, value in common.items()]
        scale = sum(request.weights.get(key, 1) for key in common) ** .5
        distance = dist(delta, [0] * len(delta)) / scale
        rows.append({**card(row), "similarity": 100 / (1 + distance), "comparable_metrics": len(common)})
        differences[row["player_id"]] = [{"metric": key, "reference": dimensions[key][0], "candidate": value}
                                         for key, value in common.items()]
    rows.sort(key=lambda row: (-row["similarity"], -row["comparable_metrics"], row["player_id"]))
    rows = rows[:request.count]
    return result(start, request, info, "similar", "Player similarity", rows,
                  "Root-mean-square standardized distance across shared positional metrics, weighted when requested. Similarity = 100 / (1 + distance). Counting metrics are per 90 minutes.",
                  reference=card(reference), comparisons={row["player_id"]: differences[row["player_id"]] for row in rows},
                  summary=f"{len(rows)} comparable players for {reference['player_name']}.", sample_size=len(selected),
                  limitations=["A club transfer is represented by the highest-minute eligible stint. Statistical similarity does not establish tactical fit or transfer feasibility."])

@router.post("/scouting/hidden-gems")
def hidden_gems(request: Gems):
    start = perf_counter()
    info, _, cohort = cohorts(request)
    if request.metric and request.metric not in PROFILES[request.position]:
        raise HTTPException(422, "Choose an available metric for this position.")
    scored = positions_scores(cohort, request.position)
    rows = []
    for row, values, ranks in scored:
        if request.maximum_value is not None and row["market_value"] > request.maximum_value:
            continue
        score = ranks.get(request.metric) if request.metric else mean(ranks.values()) if len(ranks) >= 2 else None
        if score is None or score < request.minimum_percentile:
            continue
        value = row.get("market_value")
        rows.append({**card(row), "percentile": score, "metric_value": values.get(request.metric),
                     "selection_reason": request.metric or ", ".join(sorted(ranks)),
                     "value_efficiency": score / (value / 1e6) if request.maximum_value is not None and value >= 1e5 else None})
    rows.sort(key=lambda row: (-row["percentile"], row["player_id"]))
    return result(start, request, info, "gems", "Position-relative performers", rows[:50],
                  "Midrank percentiles within eligible positional peers. Composite is the arithmetic mean of at least two recorded metric percentiles. Value efficiency uses percentile points per million only above 100,000 in one dated currency cohort.",
                  summary=f"{len(rows)} players meet the percentile threshold.", sample_size=len(scored),
                  limitations=["Performance percentiles alone do not establish that a player is undervalued."])

def solve_assignment(candidates, slots, budget):
    # Process each player once. Keep only non-dominated cost/score states for each slot mask.
    states = {0: [(0, 0.0, ())]}
    for player_id, (_, options, cost) in candidates.items():
        additions = defaultdict(list)
        for mask, paths in states.items():
            offered = set()
            for index, score in options:
                bit = 1 << index
                group = slots[index].rstrip("0123456789")
                if mask & bit or group in offered:
                    continue
                offered.add(group)
                for used, old, choices in paths:
                    total = used + cost
                    if budget is None or total <= budget:
                        additions[mask | bit].append((total, old + score, choices + ((index, player_id, score),)))
        for mask, paths in additions.items():
            if budget is None:
                states[mask] = [max([*states.get(mask, []), *paths], key=lambda item: item[1])]
                continue
            best, frontier = -1, []
            for item in sorted([*states.get(mask, []), *paths], key=lambda item: (item[0], -item[1])):
                if item[1] > best:
                    frontier.append(item)
                    best = item[1]
            states[mask] = frontier
        if sum(map(len, states.values())) > 24000:
            raise HTTPException(422, "The budget search is too broad. Narrow the cohort with a club or age filter.")
    complete = states.get((1 << len(slots)) - 1, [])
    return max(complete, key=lambda item: item[1]) if complete else None

@router.post("/lineups/optimize")
def lineup(request: Lineup):
    start = perf_counter()
    info, _, cohort = cohorts(request)
    shape = FORMATIONS[request.formation]
    slots = ["GK"] + [f"{group}{i+1}" for group, n in zip(("DEF", "MID", "FWD"), shape) for i in range(n)]
    if not request.locks.keys() <= set(slots) or len(set(request.locks.values())) != len(request.locks):
        raise HTTPException(422, "Locks must reference distinct players and valid formation slots.")
    locked_ids = set(request.locks.values())
    candidates = {}
    for group in PROFILES:
        for row, _, ranks in positions_scores(cohort, group):
            if len(ranks) < 2:
                continue
            player_id = row["player_id"]
            options = [i for i, key in enumerate(slots) if key.startswith(group)
                       and (request.locks.get(key) == player_id or (key not in request.locks and player_id not in locked_ids))]
            if not options:
                continue
            item = candidates.setdefault(player_id, (row, [], row.get("market_value", 0) or 0) if request.maximum_value is not None else (row, [], 0))
            item[1].extend((index, mean(ranks.values())) for index in options)
    if len(candidates) > 180 or (request.maximum_value is not None and len(candidates) > 80):
        raise HTTPException(422, "Narrow the eligible pool to 180 players, or 80 for a budget-constrained search.")
    solution = solve_assignment(candidates, slots, request.maximum_value)
    if solution is None:
        raise HTTPException(422, "No complete XI satisfies the positional coverage, locks and filters.")
    cost, score, choices = solution
    rows = [{"slot": slots[i], **card(candidates[player_id][0]), "performance_score": rating}
            for i, player_id, rating in sorted(choices)]
    ages = [row["age"] for row in rows if row["age"] is not None]
    return result(start, request, info, "lineup", f"Optimized {request.formation} starting XI", rows,
                  "Exact maximum total positional percentile by unique-player assignment. Budgeted assignments retain non-dominated cost and score states. Formation slots use broad position groups.",
                  summary="Complete XI optimized for the available recorded metrics.",
                  metrics={"average_age": mean(ages) if ages else None, "age_coverage": len(ages),
                           "total_market_value": cost if request.maximum_value is not None else None,
                           "mean_performance_score": score / 11}, sample_size=len(candidates),
                  limitations=["Uses position groups rather than tactical roles. At least two supported metrics per player are required."])

