from pathlib import Path

import pytest

from app import config
from app.agent import gemini_client
from app.agent.schemas import Response, Plan, Interpretation
from app.database import ingestion
from app.routes import analytics
from conftest import FIXTURES

def ask(client, dataset, question, **fields):
    response = client.post("/api/agent/ask", json={"dataset_id": dataset, "question": question, **fields})
    assert response.status_code == 200, response.text
    return Response.model_validate(response.json())

def test_upload_inspect_and_isolate(client, directory):
    payloads = [b"product,sales\nPrivate,50\n", b"product,sales\nPublic,3\n"]
    ids = []
    for name, raw in zip(["private.csv", "public.csv"], payloads):
        answer = client.post("/api/datasets/upload", files={"file": (name, raw, "text/csv")})
        assert answer.status_code == 201, answer.text
        ids.append(answer.json()["id"])
    assert ids[0] != ids[1]
    assert len(list(directory.glob("*.duckdb"))) == 2
    assert client.get(f"/api/datasets/{ids[0]}/schema").json()["tables"]["records"]["columns"][1] == {
        "name": "sales", "type": "BIGINT", "missing": 0}
    assert client.get(f"/api/datasets/{ids[0]}/preview").json()["rows"] == [{"product": "Private", "sales": 50}]
    assert client.get(f"/api/datasets/{ids[1]}/preview").json()["rows"] == [{"product": "Public", "sales": 3}]
    assert client.get(f"/api/datasets/{ids[0]}/preview?table=dataset_metadata").status_code == 404
    assert client.get("/api/analytics/standings", params={"dataset_id": ids[0]}).status_code == 422

@pytest.mark.parametrize("filename,raw", [
    ("../escape.csv", b"a\n1\n"), ("not.txt", b"a\n1"), ("bad.csv", b"a,A\n1,2"), ("width.csv", b"a,b\n1"),
    ("binary.csv", b"a\x00\n1"), ("empty.csv", b"a\n"),
])
def test_invalid_csv(filename, raw, directory):
    with pytest.raises(ValueError):
        ingestion.ingest(raw, filename)

def test_upload_limit(client, monkeypatch, directory):
    monkeypatch.setattr(config, "MAX_UPLOAD", 12)
    response = client.post("/api/datasets/upload", files={"file": ("test.csv", b"hello\n123456789", "text/csv")})
    assert response.status_code == 413

def test_football_normalization(client, football):
    overview = client.get("/api/analytics/overview", params={"dataset_id": football}).json()
    assert (overview["matches"], overview["teams"], overview["team_matches"]) == (3, 2, 6)
    assert overview["start_date"] == "2023-08-09"
    rows = client.get(f"/api/datasets/{football}/preview?table=team_matches").json()["rows"]
    assert {(r["venue"], r["points"], r["result"]) for r in rows if r["match_id"] == 1} == {("home", 3, "W"), ("away", 0, "L")}
    missing = next(r for r in rows if r["match_id"] == 3 and r["venue"] == "home")
    assert missing["shots"] is None and missing["shots_on_target"] is None
    data = client.get("/api/analytics/team/Arsenal", params={"dataset_id": football}).json()
    stats = data["stats"]
    assert stats["points"] == 7
    assert stats["goal_difference"] == 5
    assert stats["win_pct"] == pytest.approx(200 / 3)
    assert stats["shot_accuracy"] == 25
    assert stats["shot_accuracy_coverage"] == 2
    assert stats["last_five_form"] == "W D W"
    assert [r["cumulative_points"] for r in data["trend"]] == [3, 4, 7]
    assert data["form"][0]["match_date"] == "2023-08-11"

def test_default_epl():
    path = config.ROOT / "data" / "processed" / "epl-2324.duckdb"
    if not path.exists():
        pytest.skip("Run scripts/download_data.py to import the reference season.")
    values = analytics.overview()
    assert (values["matches"], values["teams"], values["team_matches"]) == (380, 20, 760)
    assert (values["start_date"], values["end_date"]) == ("2023-08-11", "2024-05-19")
    rows = {row["team"]: row for row in analytics.standings()["rows"]}
    assert (rows["Man City"]["points"], rows["Arsenal"]["points"], rows["Liverpool"]["points"]) == (91, 89, 82)
    assert rows["Man City"]["goals_scored"] == 96
    assert rows["Arsenal"]["goals_conceded"] == 29

def test_comparison(client, football):
    params = {"dataset_id": football, "team_a": "Arsenal", "team_b": "Liverpool"}
    response = client.post("/api/analytics/compare", json=params)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["radar"] == []
    assert next(item for item in result["metrics"] if item["key"] == "goals_conceded")["advantage"] == "Arsenal"
    assert client.post("/api/analytics/compare", json={**params, "team_b": "arsenal"}).status_code == 422

def test_agent_full_conversation(client, football, generic, monkeypatch):
    def model(_, payload, schema):
        if schema is Interpretation:
            assert payload["rows"]
            return schema(answer=f"Examined {len(payload['rows'])} results from the query.", insights=["Checked the recorded values."])
        question = payload["question"]
        if question == "Which team is the best?" and not payload["clarification"]:
            return Plan(status="clarification", intent="Rank teams", clarification_question="Which metric should define best?",
                        clarification_options=["League points", "Goal difference"])
        if question == "Which striker has the highest xG?":
            return Plan(status="unsupported", intent="Rank strikers by xG", limitations=["The CSV lacks player-level expected goals."])
        if question == "Show sales":
            assert payload["history"] == []
            return Plan(status="query", intent="Sales by product", sql="SELECT product, sales FROM records",
                        chart_type="bar", x_key="product", y_keys=["sales"])
        if question == "Now compare their defense.":
            assert payload["history"][-1]["clarification"] == "League points"
            return Plan(status="query", intent="Goals conceded", required_metrics=["goals_conceded"],
                        sql="SELECT team, goals_conceded FROM team_season_stats ORDER BY goals_conceded",
                        chart_type="bar", x_key="team", y_keys=["goals_conceded"])
        assert payload["clarification"] == "League points"
        return Plan(status="query", intent="Rank by points", required_metrics=["points"],
                    relevant_tables=["team_season_stats"], sql="SELECT team, points FROM team_season_stats ORDER BY points DESC",
                    chart_type="bar", chart_title="Points", x_key="team", y_keys=["points"])

    monkeypatch.setattr(gemini_client, "generate", model)
    original = "Which team is the best?"
    clarify = ask(client, football, original)
    assert clarify.status == "clarification" and clarify.sql is None
    assert clarify.clarification_options[0] == "League points"
    result = ask(client, football, original, clarification=clarify.clarification_options[0])
    assert result.status == "query", result
    assert result.chart.type == "bar" and "LIMIT 501" in result.sql
    assert result.rows[0] == {"team": "Arsenal", "points": 7}
    assert result.insights and result.execution_time_ms is not None
    history = [{"dataset_id": football, "question": original, "answer": result.answer, "clarification": "League points"}]
    next_result = ask(client, football, "Now compare their defense.", history=history)
    assert next_result.rows[0] == {"team": "Arsenal", "goals_conceded": 1}
    assert ask(client, football, "Which striker has the highest xG?").status == "unsupported"
    assert ask(client, generic, "Show sales", history=history).rows[0]["sales"] == 5

def test_rejected_sql_never_retries(client, generic, monkeypatch):
    calls = []
    def malicious(*args):
        calls.append(args)
        return Plan(status="query", intent="Drop the dataset", sql="DROP TABLE records")
    monkeypatch.setattr(gemini_client, "generate", malicious)
    result = ask(client, generic, "Drop records")
    assert result.status == "error" and result.sql is None and len(calls) == 1
    assert client.get(f"/api/datasets/{generic}/preview").json()["rows"]

def test_sql_repair_and_empty_response(client, generic, monkeypatch):
    def repair(_, payload, schema):
        assert schema is Plan
        sql = "SELECT product FROM records WHERE sales > 100" if "rejected_sql" in payload else "SELECT invalid FROM records"
        return Plan(status="query", intent="Products above threshold", sql=sql)
    monkeypatch.setattr(gemini_client, "generate", repair)
    response = ask(client, generic, "Products with sales above 100")
    assert response.status == "query", response
    assert response.answer == "No rows matched the query."
    assert response.chart is None and "Requested one schema or syntax repair" in response.workflow_steps

def test_rate_limit_preserves_playable_app(client, generic, monkeypatch):
    def unavailable(*args):
        raise gemini_client.ModelUnavailable("Gemini is rate limited. Try again shortly.")
    monkeypatch.setattr(gemini_client, "generate", unavailable)
    result = ask(client, generic, "Show sales")
    assert result.status == "error" and "rate limited" in result.answer
    assert client.get(f"/api/datasets/{generic}/preview").status_code == 200

def test_real_gemini_smoke(client, football):
    if not gemini_client.configured():
        pytest.skip("Set GEMINI_API_KEY to exercise live integration.")
    result = ask(client, football, "Show each team's league points for 2023/24 in a bar chart.")
    assert result.status == "query", result.answer
    assert result.rows and result.sql
    assert "Interpreted the returned evidence with Gemini" in result.workflow_steps

