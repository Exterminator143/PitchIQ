"""Checks against the imported samples used by the Analyst demo."""
import base64

import pytest
from pydantic import ValidationError

from app.agent.visualizations import VisualArgs, run_visualization
from app.database.connection import dataset_path
from app.routes.datasets import schema

EVENTS = "873057da41804b248d563f6afef51bde"
MATCH = {"match_id": "3869685"}
ARGENTINA = {**MATCH, "team": "Argentina"}
MESSI = "Lionel Andrés Messi Cuccittini"
MBAPPE = "Kylian Mbappé Lottin"


@pytest.mark.parametrize(("name", "args", "expected_kind"), [
    ("list_available_matches", {}, "table"),
    ("generate_team_heatmap", ARGENTINA, "heat"),
    ("generate_player_heatmap", {**MATCH, "player_name": MESSI}, "heat"),
    ("generate_shot_map", MATCH, "points"),
    ("generate_goal_map", MATCH, "points"),
    ("generate_xg_timeline", MATCH, "chart"),
    ("generate_goals_chart", MATCH, "chart"),
    ("generate_pass_map", ARGENTINA, "links"),
    ("generate_passing_network", ARGENTINA, "links"),
    ("generate_average_position_map", ARGENTINA, "points"),
    ("generate_defensive_map", ARGENTINA, "points"),
    ("generate_carry_map", ARGENTINA, "links"),
    ("generate_formation_map", ARGENTINA, "points"),
    ("generate_player_comparison_chart", {**MATCH, "player_names": [MESSI, MBAPPE]}, "chart"),
    ("generate_radar_chart", {**MATCH, "player_names": [MESSI, MBAPPE]}, "chart"),
    ("generate_scouting_report", {**MATCH, "player_name": MESSI}, "table"),
])
def test_event_artifacts(name, args, expected_kind):
    if not dataset_path(EVENTS).exists():
        pytest.skip("Import the five-match World Cup sample")
    item, = run_visualization(EVENTS, schema(EVENTS), name, args)["visualizations"]
    assert item["kind"] == expected_kind
    assert item["rows"] and item["method"] and item["source"]
    if expected_kind != "table":
        assert base64.b64decode(item["png"].partition(",")[2]).startswith(b"\x89PNG\r\n\x1a\n")
    if name == "list_available_matches":
        assert len(item["rows"]) == 5
    if name == "generate_team_heatmap":
        assert item["metrics"]["recorded_actions"] == 2335


@pytest.mark.parametrize("dataset", [
    "658e6664a9254ab5be13ca4e693bb630",
    "d3214d7f331a48aca2847706d6891e3f",
])
def test_tracking_sample(dataset):
    if not dataset_path(dataset).exists():
        pytest.skip("Import the provider tracking sample")
    item, = run_visualization(dataset, schema(dataset), "generate_tracking_visualization", {})["visualizations"]
    assert item["metrics"]["sample_frames"] == 100
    assert item["rows"] and item["png"]
    assert len({row["frame_id"] for row in item["rows"]}) == 1


def test_scouting_pdf_uses_recorded_match_data(client):
    if not dataset_path(EVENTS).exists():
        pytest.skip("Import the five-match World Cup sample")
    scout = run_visualization(EVENTS, schema(EVENTS), "generate_scouting_report", {**MATCH, "player_name": MESSI})
    player_id = scout["rows"][0]["player_id"]
    response = client.post("/api/reports/generate", json={"analysis": {
        "kind": "event_scout", "dataset_id": EVENTS, "match_id": MATCH["match_id"], "player_id": player_id,
    }})
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["result"]["rows"] == scout["rows"]
    path = "/api/reports/" + result["report_id"] + "/download"
    assert client.get(path).content.startswith(b"%PDF-")


def test_visual_arguments_disallow_extra_fields():
    with pytest.raises(ValidationError):
        VisualArgs.model_validate({"table": "outside_registry"})
