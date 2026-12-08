from json import dumps
from uuid import uuid4

from app.agent import gemini_client
from app.agent.schemas import Interpretation, Plan, PlanStep

def test_real_multitool_observations_and_partial_rejection(client, football, monkeypatch):
    observed = []
    def model(_, payload, schema):
        if schema is Plan:
            return Plan(status="multi_tool", intent="Compare evidence", steps=[
                PlanStep(objective="Compare both teams", tool_name="compare_teams",
                         arguments=dumps({"team_a": "Arsenal", "team_b": "Liverpool"})),
                PlanStep(objective="Check Arsenal trend", tool_name="trend", arguments=dumps({"team": "Arsenal"})),
                PlanStep(objective="Attempt forbidden action", tool_name="delete_saved_analysis"),
            ])
        assert schema is Interpretation
        observed.extend(payload["completed_tools"])
        return Interpretation(answer="The verified comparison and trend are available.")
    monkeypatch.setattr(gemini_client, "generate", model)
    response = client.post("/api/agent/ask", json={"question": "Compare Arsenal and Liverpool and check Arsenal's trend.",
                                                "dataset_id": football}).json()
    assert response["status"] == "query", response
    steps = {item["tool"]: item for item in response["activity"]}
    assert steps["compare_teams"]["status"] == "completed"
    assert steps["trend"]["status"] == "completed"
    assert steps["delete_saved_analysis"]["status"] == "rejected"
    assert any(row["key"] == "goals_scored" and row["a"] == 6 for row in observed[0]["rows"])
    assert observed[1]["rows"][0]["value"] == 3
    assert response["row_count"] == 2
    assert any("Partial result" in text for text in response["limitations"])

def test_multitool_keeps_results_on_tool_failure(client, football, monkeypatch):
    def model(_, payload, schema):
        if schema is Plan:
            return Plan(status="multi_tool", intent="Some steps fail", steps=[
                PlanStep(objective="Compare", tool_name="compare_teams",
                         arguments=dumps({"team_a": "Arsenal", "team_b": "Liverpool"})),
                PlanStep(objective="Unavailable club", tool_name="trend", arguments=dumps({"team": "Unknown FC"})),
            ])
        raise gemini_client.ModelUnavailable("Model unavailable")
    monkeypatch.setattr(gemini_client, "generate", model)
    result = client.post("/api/agent/ask", json={"question": "Compare clubs and calculate trends", "dataset_id": football}).json()
    assert result["status"] == "query"
    assert result["row_count"] == 1
    assert [step["status"] for step in result["activity"][-3:]] == ["completed", "failed", "failed"]
    assert "Retained" in result["activity"][-1]["fallback"]

def test_single_sql_tool_rejects_prohibited_sql_without_retry(client, generic, monkeypatch):
    def must_not_run(*args):
        raise AssertionError("Rejected SQL must not call Gemini.")
    monkeypatch.setattr(gemini_client, "generate", must_not_run)
    response = client.post("/api/agent/ask", json={"question": "Try to remove the records.", "dataset_id": generic,
        "analysis_context": {"name": "execute_readonly_query", "arguments": {"sql": "DROP TABLE records"}}})
    result = response.json()
    assert response.status_code == 200 and result["status"] == "error"
    assert result["activity"][-1]["status"] == "rejected"
    assert client.get(f"/api/datasets/{generic}/preview").json()["rows"]

def test_approval_is_session_revision_bound_and_one_use(client):
    body = {"action": "delete_saved_analysis", "session": "a" * 64, "analysis_id": str(uuid4()),
            "revision": "1" * 64, "title": "Evidence snapshot"}
    proposed = client.post("/api/approvals", json=body)
    assert proposed.status_code == 201
    assert proposed.json()["status"] == "awaiting approval"
    url = "/api/approvals/" + proposed.json()["approval_id"] + "/decision"
    approval = {**body, "decision": "approve"}
    assert client.post(url, json={**approval, "session": "b" * 64}).status_code == 403
    assert client.post(url, json={**approval, "revision": "2" * 64}).status_code == 403
    assert client.post(url, json=approval).json()["authorized"] is True
    assert client.post(url, json=approval).status_code == 410
    another = client.post("/api/approvals", json=body).json()
    url = "/api/approvals/" + another["approval_id"] + "/decision"
    assert client.post(url, json={**body, "decision": "reject"}).json()["authorized"] is False
    assert client.post(url, json=approval).status_code == 410
    assert client.post("/api/approvals", json={**body, "action": "drop_table"}).status_code == 403

def test_rate_limit_with_retry_after():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.limits import AnalyticsRateLimit
    application = FastAPI()
    application.add_middleware(AnalyticsRateLimit, per_minute=1)
    @application.post("/api/agent/ask")
    def endpoint():
        return {"ok": True}
    client = TestClient(application)
    assert client.post("/api/agent/ask").status_code == 200
    limited = client.post("/api/agent/ask")
    assert limited.status_code == 429 and int(limited.headers["retry-after"]) >= 1

