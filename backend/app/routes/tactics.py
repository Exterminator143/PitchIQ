from time import perf_counter

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.database.connection import dataset_path, open_readonly
from app.database.queries import metadata, records
from app.routes.intelligence import envelope

router = APIRouter(prefix="/api/tactics")
FILTERS = {"team": "team", "match_id": "match_id", "player_id": "player_id",
           "body_part": "body_part", "shot_type": "shot_type", "play_pattern": "play_pattern"}

class ShotFilter(BaseModel):
    dataset_id: str = Field(max_length=40)
    competition: str = Field(min_length=1, max_length=160)
    season: str = Field(min_length=1, max_length=50)
    team: str | None = Field(default=None, max_length=140)
    match_id: str | None = Field(default=None, max_length=100)
    player_id: str | None = Field(default=None, max_length=100)
    body_part: str | None = Field(default=None, max_length=100)
    shot_type: str | None = Field(default=None, max_length=100)
    play_pattern: str | None = Field(default=None, max_length=100)
    goals_only: bool = False
    min_xg: float | None = Field(default=None, ge=0, le=1)
    from_minute: int = Field(default=0, ge=0, le=180)
    to_minute: int = Field(default=180, ge=0, le=180)

class ShotComparison(BaseModel):
    first: ShotFilter
    second: ShotFilter

def shot_source(con):
    info = metadata(con)
    if info.get("dataset_type") != "events":
        raise HTTPException(422, "Select a compatible shot-event dataset in Data Hub.")
    available = {row[0] for row in con.execute("DESCRIBE shots").fetchall()}
    return info, available

@router.get("/options")
def options(dataset_id: str, competition: str, season: str):
    with open_readonly(dataset_path(dataset_id)) as con:
        _, columns = shot_source(con)
        result = {}
        for key in (*FILTERS,):
            if key not in columns:
                continue
            display = "COALESCE(player_name, player_id)" if key == "player_id" and "player_name" in columns else key
            result[key] = records(con, f"SELECT DISTINCT {key} AS id, {display} AS name FROM shots "
                f"WHERE competition = ? AND season = ? AND {key} IS NOT NULL ORDER BY name, id LIMIT 300",
                [competition, season])
        if "event_matches" in metadata(con)["tables"]:
            result["match_id"] = records(con, """SELECT match_id AS id,
              match_date || ' · ' || home_team || ' vs ' || away_team AS name FROM event_matches
              WHERE competition = ? AND season = ? ORDER BY match_date, match_id LIMIT 300""", [competition, season])
        return result

def event_evidence(request):
    start = perf_counter()
    if request.from_minute > request.to_minute:
        raise HTTPException(422, "The start minute cannot be later than the end minute.")
    with open_readonly(dataset_path(request.dataset_id)) as con:
        info, columns = shot_source(con)
        terms = ["competition = ?", "season = ?", "minute BETWEEN ? AND ?"]
        args = [request.competition, request.season, request.from_minute, request.to_minute]
        if "period" in columns:
            terms.append("(period IS NULL OR period < 5)")
        for key, column in FILTERS.items():
            value = getattr(request, key)
            if value:
                if column not in columns:
                    raise HTTPException(422, f"This dataset does not include {column}.")
                terms.append(f"{column} = ?")
                args.append(value)
        if request.min_xg is not None:
            if "xg" not in columns:
                raise HTTPException(422, "This dataset does not include xG.")
            terms.append("xg >= ?")
            args.append(request.min_xg)
        if request.goals_only:
            terms.append("outcome = 'Goal'")
        where = " AND ".join(terms)
        xg = "xg" if "xg" in columns else "CAST(NULL AS DOUBLE)"
        aggregate = f"""SELECT COUNT(*) AS total_shots, COUNT(*) FILTER (WHERE outcome = 'Goal') AS goals,
        COUNT({xg}) AS recorded_xg, SUM({xg}) AS total_xg, AVG({xg}) AS average_xg,
        CASE WHEN COUNT({xg}) > 0 THEN COUNT(*) FILTER (WHERE outcome = 'Goal' AND {xg} IS NOT NULL)
        - SUM({xg}) END AS paired_goals_minus_xg,
        COUNT(*) FILTER (WHERE x >= 102 AND y BETWEEN 18 AND 62) AS inside_box,
        COUNT(*) FILTER (WHERE NOT (x >= 102 AND y BETWEEN 18 AND 62)) AS outside_box
        FROM shots WHERE {where}"""
        evidence = f"SELECT * FROM shots WHERE {where} ORDER BY match_id, minute, shot_id LIMIT 500"
        zone = f"""SELECT CASE WHEN y < 80.0/3 THEN 'Left third' WHEN y > 160.0/3
        THEN 'Right third' ELSE 'Central third' END AS zone, COUNT(*) AS shots FROM shots WHERE {where}
        GROUP BY zone ORDER BY zone"""
        numbers = records(con, aggregate, args)[0]
        rows = records(con, evidence, args)
        zones = records(con, zone, args)
    return envelope(start, "shots", "Shot locations", info, request.season, rows,
                    [{"sql": sql, "parameters": args} for sql in (aggregate, evidence, zone)],
                    "Source coordinates use a 120 × 80 pitch oriented toward x=120. Inside-box shots have x >= 102 and 18 <= y <= 62. Goals minus xG uses rows with recorded xG.",
                    summary=f"{numbers['total_shots']} shots matched the filters; {numbers['recorded_xg']} include source xG.",
                    metrics=numbers, filters=request.model_dump(), tables={"Lateral zones": zones},
                    sample_size=numbers["total_shots"], competition=request.competition,
                    limitations=["Shootout periods are excluded where a period is recorded. The map displays up to 500 shots; aggregate totals use all matched rows."])

@router.get("/shots")
def shot_map(dataset_id: str, competition: str, season: str, team: str | None = None,
             match_id: str | None = None, player_id: str | None = None, body_part: str | None = None,
             shot_type: str | None = None, play_pattern: str | None = None, goals_only: bool = False,
             min_xg: float | None = None, from_minute: int = 0, to_minute: int = 180):
    from pydantic import ValidationError
    try:
        request = ShotFilter(**locals())
    except ValidationError as exc:
        raise HTTPException(422, "Choose valid shot filters.") from exc
    return event_evidence(request)

@router.post("/compare")
def compare_shots(request: ShotComparison):
    if (request.first.dataset_id, request.first.competition, request.first.season) != (
            request.second.dataset_id, request.second.competition, request.second.season):
        raise HTTPException(422, "Compare within one dataset, competition and season.")
    return {"status": "query", "first": event_evidence(request.first), "second": event_evidence(request.second)}

