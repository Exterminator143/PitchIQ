import importlib
import sys

import pytest

from app import config

sys.path.insert(0, str(config.ROOT / "scripts"))

def select_dataset(client, prefix):
    datasets = client.get("/api/datasets").json()
    result = next((item for item in datasets if item["name"].startswith(prefix)), None)
    if not result:
        pytest.skip("Optional real sample not imported.")
    return result

def test_five_match_statsbomb_and_spatial_queries(client):
    ds = select_dataset(client, "StatsBomb · FIFA World Cup 2022 (5 matches)")
    info = client.get(f"/api/datasets/{ds['id']}/capabilities").json()
    assert info["table_counts"]["event_matches"] == 5
    assert info["table_counts"]["events"] == 19123
    assert info["table_counts"]["shots"] == 115
    assert info["table_counts"]["players"] > 100
    assert "Passing networks" in info["visualizations"]
    scoped = {"dataset_id": ds["id"], "match_id": "3869685", "team": "Argentina"}
    spatial = client.get("/api/tactics/spatial", params=scoped)
    assert spatial.status_code == 200, spatial.text
    result = spatial.json()
    assert result["network"] and result["heatmap"]
    assert all(0 <= cell["pitch_x"] < 12 and 0 <= cell["pitch_y"] < 8 for cell in result["heatmap"])
    assert all(edge["passes"] > 0 for edge in result["network"])
    assert result["sql_queries"][0]["parameters"][:2] == ["3869685", "Argentina"]

def test_verified_metrica_frame_positions(client):
    ds = select_dataset(client, "Metrica Sample Game 1")
    params = {"dataset_id": ds["id"]}
    index = client.get("/api/tactics/tracking", params=params).json()
    assert len(index["frames"]) == 100
    response = client.get("/api/tactics/tracking", params={**params, "frame_id": index["frames"][0]})
    points = response.json()["points"]
    assert sum(point["side"] == "Ball" for point in points) == 1
    assert {"Home", "Away", "Ball"} == {point["side"] for point in points}
    assert index["data_source"]["sampling_hz"] == pytest.approx(25)

def test_verified_skillcorner_frame_positions(client):
    ds = select_dataset(client, "SkillCorner match 2017461")
    index = client.get("/api/tactics/tracking", params={"dataset_id": ds["id"]}).json()
    assert len(index["frames"]) == 100
    assert index["data_source"]["sampling_hz"] == 10
    frame = client.get("/api/tactics/tracking", params={"dataset_id": ds["id"], "frame_id": index["frames"][0]}).json()
    assert len(frame["points"]) > 1
    assert any(point["side"] == "Ball" for point in frame["points"])

def test_wyscout_coordinates_null_and_duplicate():
    normalize = importlib.import_module("import_wyscout").normalize
    event = {"id": 101, "matchId": 1, "teamId": 2, "playerId": 7, "positions": [{"x": 80, "y": 50}],
             "eventSec": 30.5, "matchPeriod": "2H", "eventName": "Shot", "tags": [{"id": 101}]}
    row = normalize([event], "Fixture league", "Fixture season")["shots"].iloc[0]
    assert (row.x, row.y, row.minute, row.outcome) == (96, 40, 45, "Goal")
    assert row.source_x == 80
    with pytest.raises(ValueError, match="Duplicate"):
        normalize([event, event], "Fixture league", "Fixture season")

def test_download_cache_validates_checksum_without_network(tmp_path):
    acquisition = importlib.import_module("acquisition")
    path = tmp_path / "sample.json"
    path.write_bytes(b"{}")
    assert acquisition.cached("https://unused.invalid", path, 128, lambda b: b) == b"{}"
    path.write_bytes(b"[]")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        acquisition.cached("https://unused.invalid", path, 128, lambda b: b)
