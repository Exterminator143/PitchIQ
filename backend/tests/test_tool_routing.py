from app.agent import gemini_client
from app.agent.schemas import Interpretation, Plan

def test_planner_selects_one_readonly_tool(client, football, monkeypatch):
    seen = []
    def generate(_, payload, schema):
        seen.append(schema)
        if schema is Plan:
            assert "simulation" in payload["tool_registry"]
            return Plan(status="tool", intent="Score scenario", tool_name="simulation",
                        tool_arguments='{"changes":[{"match_id":1,"home_goals":0,"away_goals":1}]}')
        assert payload["rows"][0]["simulated_points"] is not None
        return Interpretation(answer="The scenario changes the standings.")
    monkeypatch.setattr(gemini_client, "generate", generate)
    output = client.post("/api/agent/ask", json={"dataset_id": football, "question": "Simulate fixture 1 as 0–1."}).json()
    assert output["status"] == "query"
    assert output["analysis"]["analysis_type"] == "simulation"
    assert output["analysis"]["sql_queries"][0]["parameters"] == ["2023/24"]
    assert seen == [Plan, Interpretation]
    original = client.get("/api/scenarios/fixtures", params={"dataset_id": football}).json()
    assert original["fixtures"][0]["home_goals"] == 2

def test_tools_clarify_fixture_and_preserve_dataset_boundary(client, football, generic, monkeypatch):
    def offline(*args):
        raise gemini_client.ModelUnavailable("Gemini unavailable in this test.")
    monkeypatch.setattr(gemini_client, "generate", offline)
    request = {"dataset_id": football, "question": "What if Arsenal had won 2–0?",
        "analysis_context": {"name": "simulation", "arguments": {
            "home_team": "Arsenal", "away_team": "Liverpool", "home_goals": 2, "away_goals": 0,
        }}}
    result = client.post("/api/agent/ask", json=request).json()
    assert result["status"] == "clarification" and result["sql"] is None
    assert len(result["clarification_options"]) == 3
    resolved = client.post("/api/agent/ask", json={**request, "clarification": result["clarification_options"][1]}).json()
    assert resolved["status"] == "query" and resolved["analysis"]["analysis_type"] == "simulation"
    assert client.post("/api/agent/ask", json={**request, "dataset_id": generic}).json()["status"] == "unsupported"
    request["analysis_context"]["arguments"]["dataset_id"] = generic
    assert client.post("/api/agent/ask", json=request).json()["status"] == "unsupported"

