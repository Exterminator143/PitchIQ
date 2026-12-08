"""Live contract checks using the full imported Premier League dataset."""

import pytest

from app import config
from app.agent.gemini_client import configured

pytestmark = pytest.mark.skipif(
    not configured() or not (config.DATA / "epl-2324.duckdb").is_file(),
    reason="Requires Gemini credentials and the imported reference season.",
)

def ask(client, question, **context):
    response = client.post("/api/agent/ask", json={
        "dataset_id": "epl-2324", "question": question, **context,
    })
    assert response.status_code == 200, response.text
    return response.json()

def check_result(result, chart_type="bar"):
    assert result["status"] == "query", result
    assert result["sql"].upper().startswith("SELECT")
    assert result["execution_time_ms"] is not None
    assert result["row_count"] == len(result["rows"]) > 0
    assert "Executed SQL in the isolated read-only worker" in result["workflow_steps"]
    assert "Interpreted the returned evidence with Gemini" in result["workflow_steps"], result
    chart = result["chart"]
    assert chart["type"] == chart_type, result
    x, ys = chart["x_key"], chart["y_keys"]
    assert len(ys) == 1
    assert {x, *ys} <= set(result["columns"])
    assert all(type(row[ys[0]]) in (int, float) for row in result["rows"])
    return [(row[x], row[ys[0]]) for row in result["rows"]]

def test_live_clear_ranking_and_grounded_explanation(client):
    result = ask(client, "Which five Premier League teams scored the most goals in 2023/24? Show a bar chart.")
    expected = [("Man City", 96), ("Arsenal", 91), ("Liverpool", 86), ("Newcastle", 85), ("Chelsea", 77)]
    assert check_result(result) == expected
    for value in (96, 91, 86, 85, 77):
        assert str(value) in result["answer"]
    assert "sample" not in " ".join(result["limitations"]).lower()

def test_live_ambiguity_and_clarification(client):
    question = "Which team is the best?"
    response = ask(client, question)
    assert response["status"] == "clarification", response
    assert response["clarification_question"] and len(response["clarification_options"]) >= 2
    assert response["sql"] is None and not response["rows"]
    points = next((option for option in response["clarification_options"] if "point" in option.lower()), None)
    assert points, response
    followup = ask(client, question, clarification=points)
    assert followup["status"] == "query", followup
    assert followup["sql"] and followup["row_count"] == 1
    assert {"Man City", 91} <= set(followup["rows"][0].values()), followup
    assert "91" in followup["answer"] and "city" in followup["answer"].lower()
    assert "Interpreted the returned evidence with Gemini" in followup["workflow_steps"]

def test_live_context_followup(client):
    question = "Compare Arsenal and Liverpool by goals scored in 2023/24. Show a bar chart."
    first = ask(client, question)
    assert dict(check_result(first)) == {"Arsenal": 91, "Liverpool": 86}
    followup = ask(client, "Now compare their goals conceded. Show a bar chart.", history=[
        {"dataset_id": "epl-2324", "question": question, "answer": first["answer"]},
    ])
    assert dict(check_result(followup)) == {"Arsenal": 29, "Liverpool": 41}
    assert all(term in followup["answer"] for term in ("Arsenal", "29", "Liverpool", "41"))

def test_live_chronological_line_chart(client):
    result = ask(client, "Show Arsenal's cumulative league points after each match in 2023/24. Use a line chart with match dates on the x-axis.")
    points = check_result(result, chart_type="line")
    assert len(points) == 38
    assert points == sorted(points)
    assert points[-1][1] == 89
    assert all(a[1] <= b[1] for a, b in zip(points, points[1:]))

def test_live_unsupported_player_xg(client):
    response = ask(client, "Which striker has the highest xG?")
    assert response["status"] == "unsupported", response
    assert response["sql"] is None and response["chart"] is None
    assert not response["rows"]
    assert "xg" in response["answer"].lower() or "expected goals" in response["answer"].lower()

