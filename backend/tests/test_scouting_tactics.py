import pytest

from app.database.specialized import ingest_players, ingest_shots
from app.routes.scouting import metric_value, percentile
from test_specialized import SHOT_CSV

@pytest.fixture
def roster(directory):
    header = "player_id,player_name,team,competition,season,position,minutes,age,goals,shots,tackles,interceptions,key_passes,assists,saves,clean_sheets,market_value,currency,valuation_date"
    rows = []
    for code, number in [("GK", 3), ("DEF", 5), ("MID", 5), ("FWD", 5)]:
        for i in range(number):
            player_id = f"{code}{i}"
            metrics = [i+1, (i+1)*2, i+1, i+2, i+1, i+2, i+10, i+1]
            rows.append(",".join(map(str, [player_id, "Same Name" if i < 2 else player_id, "Club",
                "League", "2024", code, 900, 19+i, *metrics, 1_000_000 + i*100_000, "EUR", "2024-06-30"])))
    csv = "\n".join([header, *rows]).encode()
    return ingest_players(csv, "test-players.csv", "player_stats", {})["id"]

def scope(roster):
    return {"dataset_id": roster, "competition": "League", "season": "2024"}

def test_similarity_position_filter_and_duplicate_names(client, roster):
    result = client.post("/api/scouting/similar", json={**scope(roster), "player_id": "FWD0"})
    assert result.status_code == 200, result.text
    result = result.json()
    assert result["reference"]["player_id"] == "FWD0"
    assert result["rows"][0]["player_id"] == "FWD1"
    assert all(row["position"] == "FWD" and row["comparable_metrics"] >= 2 for row in result["rows"])
    assert metric_value({"goals": 4, "minutes": 360}, "goals") == 1
    assert metric_value({"goals": None, "minutes": 360}, "goals") is None

def test_gems_percentile_and_dated_valuation_filter(client, roster):
    assert percentile([10, 20, 20, 30], 20) == 50
    result = client.post("/api/scouting/hidden-gems", json={**scope(roster), "position": "FWD",
        "metric": "goals", "minimum_percentile": 50, "maximum_age": 22, "maximum_value": 1_200_000,
        "currency": "EUR", "valuation_date": "2024-06-30"})
    assert result.status_code == 200, result.text
    rows = result.json()["rows"]
    assert rows and all(row["age"] <= 22 and row["market_value"] <= 1_200_000 for row in rows)
    assert client.post("/api/scouting/hidden-gems", json={**scope(roster), "position": "FWD",
        "maximum_value": 1_000_000}).status_code == 422

def test_lineup_requires_unique_compatible_players_locks_and_budget(client, roster):
    data = {**scope(roster), "formation": "4-3-3", "locks": {"GK": "GK0"},
            "maximum_value": 14_000_000, "currency": "EUR", "valuation_date": "2024-06-30"}
    response = client.post("/api/lineups/optimize", json=data)
    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result["rows"]) == len({row["player_id"] for row in result["rows"]}) == 11
    assert result["rows"][0]["slot"] == "GK" and result["rows"][0]["player_id"] == "GK0"
    assert all(row["slot"].startswith(row["position"]) for row in result["rows"])
    assert result["metrics"]["total_market_value"] <= 14_000_000
    partial = client.post("/api/lineups/optimize", json={**data, "maximum_value": 10_000_000})
    assert partial.status_code == 200 and partial.json()["lineup_status"] == "infeasible"
    assert 0 < len(partial.json()["rows"]) < 11
    assert partial.json()["metrics"]["total_market_value"] <= 10_000_000
    assert client.post("/api/lineups/optimize", json={**data, "locks": {"GK": "FWD0"}}).status_code == 422

def test_shots_coordinate_xg_goal_filters_and_dataset_isolation(client, directory):
    info = ingest_shots(SHOT_CSV, "shots.csv", {})
    params = {"dataset_id": info["id"], "competition": "League", "season": "2024"}
    result = client.get("/api/tactics/shots", params=params).json()
    assert [(r["x"], r["y"]) for r in result["rows"]] == [(108, 40), (90, 4)]
    assert result["metrics"]["inside_box"] == result["metrics"]["outside_box"] == 1
    assert result["metrics"]["total_xg"] == pytest.approx(.4)
    assert result["metrics"]["recorded_xg"] == 1
    goals = client.get("/api/tactics/shots", params={**params, "goals_only": "true"}).json()
    assert len(goals["rows"]) == 1 and goals["rows"][0]["shot_id"] == "s1"
    output = client.post("/api/tactics/compare", json={"first": {**params, "team": "A"}, "second": {**params, "team": "B"}})
    assert output.status_code == 200
    assert output.json()["second"]["metrics"]["total_xg"] is None
    assert client.post("/api/tactics/compare", json={"first": params, "second": {**params, "season": "2025"}}).status_code == 422
