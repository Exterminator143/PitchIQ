from contextlib import contextmanager

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.database.connection import dataset_path, open_readonly
from app.database.queries import metadata, records

router = APIRouter(prefix="/api/analytics")
STANDING_ORDER = "points DESC, goal_difference DESC, goals_scored DESC, team"
AXES = {"goals_scored": "goals_per_match", "goals_conceded": "goals_conceded_per_match",
        "win_pct": "win_pct", "points_per_match": "points_per_match",
        "shots_per_match": "shots_per_match", "shot_accuracy": "shot_accuracy", "clean_sheet_pct": "clean_sheet_pct"}

def require_football(con):
    if not metadata(con)["football"]:
        raise HTTPException(422, "Football dashboards require a compatible match CSV. Use the Analyst for generic CSVs.")

def competition_options(con):
    columns = {row[0] for row in con.execute("DESCRIBE matches").fetchall()}
    if "competition" not in columns:
        return []
    return [row[0] for row in con.execute(
        "SELECT DISTINCT competition FROM matches ORDER BY competition").fetchall()]


@contextmanager
def football_connection(dataset_id, competition=None):
    with open_readonly(dataset_path(dataset_id)) as con:
        require_football(con)
        available = competition_options(con)
        if competition and competition not in available:
            raise HTTPException(404, "Competition not found in this dataset.")
        if not competition and len(available) > 1:
            raise HTTPException(422, "Choose a competition before running this league analysis.")
        if competition and len(available) > 1:
            for table in ("matches", "team_matches", "team_season_stats"):
                con.execute(f"CREATE TEMP TABLE {table} AS SELECT * FROM main.{table} WHERE competition = ?", [competition])
        yield con


def select_season(con, season):
    require_football(con)
    seasons = [row[0] for row in con.execute("SELECT DISTINCT season FROM matches ORDER BY season DESC").fetchall()]
    if season and season not in seasons:
        raise HTTPException(404, "Season not found.")
    return season or seasons[0]

def resolve_team(con, team, season):
    matches = con.execute("SELECT team FROM team_season_stats WHERE lower(team) = lower(?) AND season = ?", [team, season]).fetchall()
    if len(matches) != 1:
        raise HTTPException(404, "Team not found in the selected season.")
    return matches[0][0]

def league(con, season):
    return records(con, f"""SELECT *, goals_conceded / NULLIF(played, 0) AS goals_conceded_per_match
                           FROM team_season_stats WHERE season = ? ORDER BY {STANDING_ORDER}""", [season])

@router.get("/overview")
def overview(dataset_id: str = "epl-2324"):
    with open_readonly(dataset_path(dataset_id)) as con:
        info = metadata(con)
        if not info["football"]:
            return {**info, "matches": None, "teams": None, "seasons": [], "start_date": None, "end_date": None}
        totals = records(con, """SELECT COUNT(*) AS matches, MIN(match_date) AS start_date,
                                      MAX(match_date) AS end_date, SUM(home_goals + away_goals) AS goals
                               FROM matches""")[0]
        seasons = [r[0] for r in con.execute("SELECT DISTINCT season FROM matches ORDER BY season DESC").fetchall()]
        teams, team_matches = con.execute("SELECT COUNT(DISTINCT team), COUNT(*) FROM team_matches").fetchone()
        competitions = competition_options(con)
        pairs = records(con, "SELECT DISTINCT competition, season FROM matches ORDER BY season DESC, competition") if competitions else []
        return {**info, **totals, "teams": teams, "team_matches": team_matches, "seasons": seasons,
                "competitions": competitions, "competition_seasons": pairs}

@router.get("/standings")
def standings(dataset_id: str = "epl-2324", season: str | None = None, competition: str | None = None):
    with football_connection(dataset_id, competition) as con:
        season = select_season(con, season)
        return {"season": season, "rows": league(con, season)}

@router.get("/teams")
def teams(dataset_id: str = "epl-2324", season: str | None = None, competition: str | None = None):
    with football_connection(dataset_id, competition) as con:
        season = select_season(con, season)
        return {"season": season, "teams": [row[0] for row in con.execute(
            "SELECT team FROM team_season_stats WHERE season = ? ORDER BY team", [season]).fetchall()]}

@router.get("/team/{team}")
def team_summary(team: str, dataset_id: str = "epl-2324", season: str | None = None, competition: str | None = None):
    with football_connection(dataset_id, competition) as con:
        season = select_season(con, season)
        team = resolve_team(con, team, season)
        args = [season, team]
        stats = records(con, "SELECT * FROM team_season_stats WHERE season = ? AND team = ?", args)[0]
        venues = records(con, """SELECT venue, COUNT(*) AS played, SUM(points) AS points, AVG(points) AS points_per_match
                             FROM team_matches WHERE season = ? AND team = ? GROUP BY venue ORDER BY venue DESC""", args)
        trend = records(con, """SELECT match_date, opponent, result, venue,
                            SUM(points) OVER games AS cumulative_points,
                            SUM(goals_for) OVER games AS cumulative_goals
                            FROM team_matches WHERE season = ? AND team = ?
                            WINDOW games AS (ORDER BY match_date, match_id ROWS UNBOUNDED PRECEDING)
                            ORDER BY match_date, match_id""", args)
        return {"stats": stats, "venues": venues, "trend": trend, "form": list(reversed(trend[-5:]))}

class Compare(BaseModel):
    dataset_id: str = "epl-2324"
    season: str | None = None
    competition: str | None = Field(default=None, max_length=160)
    team_a: str = Field(min_length=1, max_length=150)
    team_b: str = Field(min_length=1, max_length=150)

@router.post("/compare")
def compare(request: Compare):
    with football_connection(request.dataset_id, request.competition) as con:
        season = select_season(con, request.season)
        a = resolve_team(con, request.team_a, season)
        b = resolve_team(con, request.team_b, season)
        if a == b:
            raise HTTPException(422, "Choose two distinct teams.")
        rows = league(con, season)
    by_team = {row["team"]: row for row in rows}
    radar, metrics = [], []
    for key, axis in AXES.items():
        first, second = by_team[a][key], by_team[b][key]
        advantage = None
        if first is not None and second is not None and first != second:
            advantage = a if (first < second if key == "goals_conceded" else first > second) else b
        metrics.append({"key": key, "a": first, "b": second, "advantage": advantage})
        values = [row[axis] for row in rows if row[axis] is not None]
        x, y = by_team[a][axis], by_team[b][axis]
        if len(values) < 3 or x is None or y is None:
            continue
        def percentile(value):
            worse = sum(v > value if key == "goals_conceded" else v < value for v in values)
            tied = values.count(value)
            return round(100 * (worse + (tied - 1) / 2) / (len(values) - 1), 1)
        radar.append({"key": key, "a": percentile(x), "b": percentile(y), "peer_count": len(values)})
    return {"season": season, "team_a": a, "team_b": b, "metrics": metrics,
            "radar": radar if len(radar) >= 3 else []}

