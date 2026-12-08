from contextlib import contextmanager
import csv
from io import StringIO

from app.agent import gemini_client
from app.routes import intelligence

def test_discovery_bounded_and_small_sample(client, football, monkeypatch):
    calls = []
    original = intelligence.records

    def tracked(con, sql, args):
        calls.append((sql, args))
        return original(con, sql, args)

    monkeypatch.setattr(intelligence, "records", tracked)
    result = client.post("/api/discover", json={"dataset_id": football}).json()
    assert result["rows"] == []
    assert result["sample_size"] == 0
    assert len(calls) == len(result["sql_queries"]) == 1

def test_discovery_real_benchmark(client):
    from app import config
    import pytest
    if not (config.DATA / "epl-2324.duckdb").exists():
        pytest.skip("Reference season is not imported.")
    response = client.post("/api/discover", json={"category": "attack"})
    assert response.status_code == 200, response.text
    result = response.json()
    [finding] = result["rows"]
    assert finding["team"] == "Man City"
    assert finding["value"] == pytest.approx(96 / 38, abs=.001)
    assert finding["league_mean"] == pytest.approx(1246 / 760, abs=.001)
    assert finding["peer_teams"] == 20

def test_opposition_report_and_invalid_reference(client, football, monkeypatch):
    def interpret(_, payload, cls):
        assert payload["metrics"]["points"] == 7
        return cls(answer="Arsenal earned seven points.", insights=["Arsenal won two of three fixtures."])
    monkeypatch.setattr(gemini_client, "generate", interpret)
    args = {"dataset_id": football, "team": "Arsenal", "own_team": "Liverpool"}
    response = client.post("/api/opposition/report", json=args)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["metrics"]["league_rank"] == 1
    assert result["metrics"]["goals_scored"] == 6
    assert len(result["tables"]["Against reference team"]) == 3
    assert len(result["tables"]["Points dropped"]) == 1
    assert result["insights"]
    assert client.post("/api/opposition/report", json={**args, "team": "unknown"}).status_code == 404
    assert client.post("/api/opposition/report", json={**args, "own_team": "arsenal"}).status_code == 422

def test_trend_weighted_rolling_and_validation(client, football):
    args = {"dataset_id": football, "team": "Arsenal", "window": 2, "metric": "shot_accuracy"}
    response = client.get("/api/trends/team", params=args)
    assert response.status_code == 200, response.text
    result = response.json()
    assert [row["value"] for row in result["rows"]] == [50, 20, None]
    assert [row["rolling"] for row in result["rows"]] == [None, 25, None]
    assert result["data_coverage"] == {"recorded": 2, "total": 3}
    assert client.get("/api/trends/team", params={**args, "window": 0}).status_code == 422
    assert client.get("/api/trends/team", params={**args, "metric": "xg"}).status_code == 422

def test_export_escapes_csv_and_spreadsheet_formulas(client):
    response = client.post("/api/export/csv", json={
        "title": "../analysis", "columns": ["@name", "amount", "notes"],
        "rows": [{"@name": "  =1+1", "amount": -12, "notes": 'a,"b"\nc'}, {"@name": "\tbad", "notes": None}],
    })
    assert response.status_code == 200
    assert 'filename="analysis.csv"' in response.headers["content-disposition"]
    assert list(csv.reader(StringIO(response.text))) == [
        ["'@name", "amount", "notes"], ["'  =1+1", "-12", 'a,"b"\nc'], ["'\tbad", "", ""],
    ]

