import pytest

from app import config
from app.routes import match_lab

def test_simulation_updates_both_sides_without_writes(client, football):
    before = client.get("/api/scenarios/fixtures", params={"dataset_id": football}).json()
    params = {"dataset_id": football, "changes": [
        {"match_id": 1, "home_goals": 0, "away_goals": 3},
        {"match_id": 2, "home_goals": 0, "away_goals": 1},
    ]}
    response = client.post("/api/scenarios/simulate", json=params)
    assert response.status_code == 200, response.text
    result = {row["team"]: row for row in response.json()["rows"]}
    assert (result["Arsenal"]["original_points"], result["Arsenal"]["simulated_points"]) == (7, 6)
    assert (result["Liverpool"]["original_points"], result["Liverpool"]["simulated_points"]) == (1, 3)
    assert (result["Arsenal"]["goal_difference_change"], result["Liverpool"]["goal_difference_change"]) == (-4, 4)
    assert before == client.get("/api/scenarios/fixtures", params={"dataset_id": football}).json()
    assert client.post("/api/scenarios/simulate", json={**params, "changes": params["changes"] * 2}).status_code == 422
    assert client.post("/api/scenarios/simulate", json={**params, "changes": [{"match_id": 1, "home_goals": -1, "away_goals": 2}]}).status_code == 422

def test_prediction_minimum_samples(client, football):
    refs = {"home_team": "Arsenal", "away_team": "Liverpool"}
    small = client.post("/api/predictions/match", json={**refs, "dataset_id": football})
    assert small.status_code == 422

def test_probability_integrity(client):
    refs = {"home_team": "Arsenal", "away_team": "Liverpool"}
    if not (config.DATA / "epl-2324.duckdb").exists():
        pytest.skip("Reference season is not imported.")
    result = client.post("/api/predictions/match", json={**refs, "training_end": "2024-04-01", "recent_weight": .4})
    assert result.status_code == 200, result.text
    result = result.json()
    assert sum(row["probability_pct"] for row in result["rows"]) == pytest.approx(100)
    assert sum(row["probability"] for row in result["scoreline_matrix"]) == pytest.approx(1)
    assert sum(row["probability_pct"] for row in result["tables"]["Total goals distribution"]) == pytest.approx(100)
    assert len(result["tables"]["Recorded meetings"]) == 2

def test_backtest_never_uses_same_or_later_date(client, football, monkeypatch):
    calls = []
    def model(prior, home, away, weight):
        calls.append([(row["match_date"]) for row in prior])
        return {"probabilities": {"Home win": .5, "Draw": .25, "Away win": .25}}
    monkeypatch.setattr(match_lab, "predict", model)
    result = client.post("/api/predictions/backtest", json={"dataset_id": football})
    assert result.status_code == 200, result.text
    assert calls == [[], ["2023-08-09"], ["2023-08-09", "2023-08-10"]]
    assert result.json()["sample_size"] == 3

def test_report_pdf_and_uuid_controls(client, football):
    response = client.post("/api/reports/generate", json={"analysis": {
        "kind": "opposition", "dataset_id": football, "team": "Arsenal", "interpret": False,
    }})
    assert response.status_code == 201, response.text
    report_id = response.json()["report_id"]
    assert response.json()["result"]["metrics"]["points"] == 7
    file = client.get(f"/api/reports/{report_id}/download")
    assert file.headers["content-type"] == "application/pdf"
    assert file.content.startswith(b"%PDF-") and file.content.strip().endswith(b"%%EOF")
    assert client.get("/api/reports/not-a-uuid/download").status_code == 422
    assert client.get("/api/reports/00000000-0000-0000-0000-000000000000/download").status_code == 404

