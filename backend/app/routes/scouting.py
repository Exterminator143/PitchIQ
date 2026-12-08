from collections import Counter
from decimal import Decimal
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
    unit: Literal["full", "attack"] = "full"
    allow_minutes_fallback: bool = True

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
    names = {"GK": "GK", "GKP": "GK", "GOALKEEPER": "GK", "DF": "DEF", "DEF": "DEF", "DEFENDER": "DEF", "CB": "DEF",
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

def cohorts(request, *, scoped=None, require_valuations=True):
    if (request.maximum_value is not None) and not (request.currency and request.valuation_date):
        raise HTTPException(422, "For budget filters provide one currency and a valuation date.")
    data = scoped if scoped is not None else players(request.dataset_id, request.competition, request.season)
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
        if require_valuations and not cohort:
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

def positions_scores(cohort, group, keys=None):
    eligible = [row for row in cohort if group in position_groups(row)]
    keys = PROFILES[group] if keys is None else keys
    metrics = [{key: metric_value(row, key) for key in keys} for row in eligible]
    population = {key: [cell[key] for cell in metrics if cell[key] is not None] for key in keys}
    # Compute midrank once per recorded value rather than once per player.
    lookup = {}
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

ATTACK_PROFILES = {
    "MID": ("key_passes", "expected_assists", "assists"),
    "FWD": ("goals", "expected_goals", "shots", "expected_assists", "key_passes"),
}


def prepare_lineup(request):
    if request.minimum_age is not None and request.maximum_age is not None and request.minimum_age > request.maximum_age:
        raise HTTPException(422, "Minimum age cannot exceed maximum age.")
    data = players(request.dataset_id, request.competition, request.season)
    source = data["rows"]
    supported = {key: any(row.get(key) is not None for row in source)
                 for key in ("minutes", "age", "team", "nationality")}
    valuations = {(row["currency"], row["valuation_date"]) for row in source
                  if row.get("currency") and row.get("valuation_date") and row.get("market_value") is not None}
    supported["budget"] = bool(valuations)
    for key, requested in (("age", request.minimum_age is not None or request.maximum_age is not None),
                           ("nationality", bool(request.nationality)), ("budget", request.maximum_value is not None)):
        if source and requested and not supported[key]:
            raise HTTPException(422, f"The selected scope does not support the {key} filter.")
    info, _, cohort = cohorts(request, scoped=data, require_valuations=False)
    shape = FORMATIONS[request.formation]
    slots = ["GK"] + [f"{group}{i+1}" for group, n in zip(("DEF", "MID", "FWD"), shape) for i in range(n)]
    profiles = PROFILES
    if request.unit == "attack":
        slots = [slot for slot in slots if slot.startswith(("MID", "FWD"))]
        profiles = ATTACK_PROFILES
    if not request.locks.keys() <= set(slots) or len(set(request.locks.values())) != len(request.locks):
        raise HTTPException(422, "Locks must reference distinct players and valid formation slots.")
    candidates = {}
    coverage = []
    needs = Counter(slot.rstrip("0123456789") for slot in slots)
    for group, keys in profiles.items():
        scored = positions_scores(cohort, group, keys)
        ranked_metrics = {key for _, _, ranks in scored for key in ranks}
        performance = [(row, ranks) for row, _, ranks in scored if len(ranks) >= 2]
        minutes_pool = [row for row, _, _ in scored if position_groups(row) == [group]]
        fallback = request.allow_minutes_fallback and group in {"GK", "DEF"} and not performance and bool(minutes_pool)
        if fallback:
            most_minutes = max(row["minutes"] for row in minutes_pool)
            profiles_for_group = [(row, 100 * row["minutes"] / most_minutes, {}) for row in minutes_pool]
        else:
            profiles_for_group = [(row, mean(ranks.values()), ranks) for row, ranks in performance]
        for row, score, ranks in profiles_for_group:
            cost = Decimal(str(row["market_value"])) if request.maximum_value is not None else Decimal(0)
            item = candidates.setdefault(row["player_id"], (row, {}, cost))
            item[1][group] = {"score": score, "ranks": ranks, "minutes_fallback": fallback}
        coverage.append({"position": group, "needed": needs[group], "position_eligible": len(scored),
                         "eligible": len(profiles_for_group), "minutes_fallback": fallback,
                         "missing_metrics": [key for key in keys if key not in ranked_metrics]})
    for slot, identity in request.locks.items():
        candidate = candidates.get(identity)
        if candidate is None or slot.rstrip("0123456789") not in candidate[1]:
            raise HTTPException(422, f"The locked player for {slot} has no eligible recorded profile under these filters.")
    budget = Decimal(str(request.maximum_value)) if request.maximum_value is not None else None
    if budget is not None and sum(candidates[identity][2] for identity in request.locks.values()) > budget:
        raise HTTPException(422, "The locked players exceed the selected budget.")
    return info, slots, candidates, budget, {
        "coverage": coverage, "eligible_players": len(candidates), "supported_filters": supported,
        "valuation_cohorts": [{"currency": currency, "date": date} for currency, date in sorted(valuations)],
        "slots": slots,
    }


@router.post("/lineups/preflight")
def lineup_preflight(request: Lineup):
    return prepare_lineup(request)[-1]


# Schematic position numbers in display order, independent of players' shirt numbers.
FORMATION_NUMBERS = {
    "4-3-3": (1, 3, 5, 4, 2, 8, 6, 10, 11, 9, 7),
    "4-4-2": (1, 3, 5, 4, 2, 11, 8, 6, 7, 10, 9),
    "4-2-3-1": (1, 3, 5, 4, 2, 8, 6, 11, 10, 7, 9),
    "3-5-2": (1, 3, 5, 4, 11, 8, 6, 10, 2, 9, 7),
    "3-4-3": (1, 3, 5, 4, 11, 8, 6, 2, 10, 9, 7),
}


def lineup_points(rows, slots, formation):
    shape = FORMATIONS[formation]
    full_slots = ["GK"] + [f"{group}{i+1}" for group, n in zip(("DEF", "MID", "FWD"), shape) for i in range(n)]
    position_numbers = dict(zip(full_slots, FORMATION_NUMBERS[formation]))
    def lane(slot):
        role = slot.rstrip("0123456789")
        if formation == "4-2-3-1" and role == "MID":
            return 54 if int(slot[3:]) <= 2 else 73
        return {"GK": 12, "DEF": 34, "MID": 62, "FWD": 96}[role]

    lanes = {}
    for slot in slots:
        lanes.setdefault(lane(slot), []).append(slot)
    return [{**row, "position_number": position_numbers[row["slot"]], "x": lane(row["slot"]),
             "y": 80 * (lanes[lane(row["slot"])].index(row["slot"]) + 1) / (len(lanes[lane(row["slot"])]) + 1)}
            for row in rows]


def lineup_card(slot, score, row, profile):
    fallback = profile["minutes_fallback"]
    return {"slot": slot, **card(row),
            "selection_basis": "Recorded minutes" if fallback else "Positional performance",
            "performance_score": None if fallback else round(score, 2)}


@router.post("/lineups/optimize")
def lineup(request: Lineup):
    from app.agent.raster import render_png
    from app.lineup_solver import TIME_LIMIT, solve_assignment

    start = perf_counter()
    info, slots, candidates, budget, preflight = prepare_lineup(request)
    choices, solver_status = solve_assignment(candidates, slots, request.locks, budget)
    by_slot = {slot: (identity, score) for slot, identity, score in choices}
    rows, radars, alternatives = [], {}, []
    selected = {identity for identity, _ in by_slot.values()}
    cost = sum((candidates[identity][2] for identity in selected), Decimal(0))
    for slot in slots:
        group = slot.rstrip("0123456789")
        if slot in by_slot:
            identity, score = by_slot[slot]
            row, profiles, _ = candidates[identity]
            rows.append(lineup_card(slot, score, row, profiles[group]))
            radars[identity] = [{"metric": key, "percentile": round(value, 2)} for key, value in profiles[group]["ranks"].items()]
        if slot not in request.locks:
            starter_cost = candidates[by_slot[slot][0]][2] if slot in by_slot else Decimal(0)
            options = [(identity, profile[group]["score"]) for identity, (_, profile, value) in candidates.items()
                       if identity not in selected and group in profile and (budget is None or cost - starter_cost + value <= budget)]
            for identity, score in sorted(options, key=lambda item: (-item[1], item[0]))[:2]:
                row, profile, _ = candidates[identity]
                alternatives.append(lineup_card(slot, score, row, profile[group]))
    complete = len(rows) == len(slots)
    lineup_status = solver_status if complete else "infeasible" if solver_status == "optimal" else "unresolved"
    target = "starting XI" if request.unit == "full" else "attacking unit"
    title = f"{request.formation} {target}"
    summary = (f"Selected {len(rows)} of {len(slots)} slots. Target status: {lineup_status}. "
               f"Solver status: {solver_status.replace('_', ' ')}.")
    minutes_picks = sum(row["performance_score"] is None for row in rows)
    if minutes_picks:
        summary += f" Selected {minutes_picks} goalkeeper or defender slots using recorded minutes."
    performance_scores = [row["performance_score"] for row in rows if row["performance_score"] is not None]
    valuation_keys = {(row["currency"], row["valuation_date"]) for row in rows}
    valued = bool(rows) and len(valuation_keys) == 1 and all(row["market_value"] is not None and row["currency"] and row["valuation_date"] for row in rows)
    total = sum(row["market_value"] for row in rows) if valued else None
    substitutes = []
    bench_ids = set()
    for group in dict.fromkeys(slot.rstrip("0123456789") for slot in slots):
        option = next((row for row in alternatives if row["slot"].startswith(group)
                       and row["player_id"] not in bench_ids), None)
        if option:
            substitutes.append(option)
            bench_ids.add(option["player_id"])
    ages = [row["age"] for row in rows if row["age"] is not None]
    method = ("Sparse binary assignment maximizes filled slots, then total positional midrank score. "
              "Each performance score averages at least two recorded metric percentiles. Counting metrics are per 90. "
              "Formation slots enforce recorded broad position eligibility.")
    if any(entry["minutes_fallback"] for entry in preflight["coverage"]):
        method += (" When no goalkeeper or defender meets the performance threshold for their role, "
                   "the optional minutes fallback ranks players listed only in that broad position by recorded playing time.")
    artifacts = []
    if rows:
        artifact = {"kind": "points", "title": title, "rows": lineup_points(rows, slots, request.formation),
                    "chart": None, "method": method, "source": info["name"], "match": f"{request.competition} {request.season}",
                    "scope": {"competition": request.competition, "season": request.season},
                    "context": {"name": "lineup", "arguments": request.model_dump(exclude={"dataset_id"})}}
        artifact["png"] = render_png(artifact)
        artifacts.append(artifact)
    return result(start, request, info, "lineup", title, rows, method, summary=summary, preflight=preflight,
                  lineup_status=lineup_status, solver_status=solver_status, radars=radars, visualizations=artifacts,
                  metrics={"average_age": mean(ages) if ages else None, "age_coverage": len(ages),
                           "total_market_value": total,
                           "currency": rows[0]["currency"] if valued else None,
                           "valuation_date": rows[0]["valuation_date"] if valued else None,
                           "mean_performance_score": mean(performance_scores) if performance_scores else None,
                           "minutes_fallback_players": minutes_picks,
                           "filled_slots": len(rows), "target_slots": len(slots), "solver_status": solver_status,
                           "lineup_status": lineup_status, "solver_timeout_seconds": TIME_LIMIT},
                  tables={"Suggested substitutes": substitutes, "Alternative candidates by slot": alternatives}, sample_size=len(candidates),
                  limitations=["Position groups describe eligibility rather than tactical roles.",
                               *(["Recorded minutes measure playing time. Defensive and goalkeeper performance is unavailable for minutes-based picks."] if minutes_picks else []),
                               "Alternatives are individual substitutions, not a jointly optimized bench.",
                               "Valuations use the recorded currency and date in the imported source."])
