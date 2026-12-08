import pytest

from app import config
from app.database.specialized import ingest_players, ingest_shots

PLAYER_CSV = b"""Registration,Player,Club,Competition,Season,Pos,Min,Gls
0001,Same Name,Club A,League,2024,FW,450,5
0002,Same Name,Club B,League,2024,FW,900,
0001,Same Name,Club B,League,2024,FW,900,1
"""
SHOT_CSV = b"""shot_id,match_id,team,competition,season,x,y,minute,outcome,xg
s1,m1,A,League,2024,108,40,34,Goal,.4
s2,m1,B,League,2024,90,4,56,Saved,
"""

def test_player_mapping_stable_id_scope_and_missing(client, directory):
    from json import dumps
    response = client.post("/api/datasets/upload/football-data",
        data={"kind": "player_stats", "mapping": dumps({"player_id": "Registration"})},
        files={"file": ("source.csv", PLAYER_CSV, "text/csv")})
    assert response.status_code == 201, response.text
    info = response.json()
    assert (directory / f"{info['id']}.source.csv").read_bytes() == PLAYER_CSV
    capability = client.get(f"/api/datasets/{info['id']}/capabilities").json()
    assert capability["seasons"] == ["2024"]
    assert "player_scout" in capability["supported_features"]
    assert capability["missing_data_summary"]["player_season_stats"]["goals"] == 1
    preview = client.get(f"/api/datasets/{info['id']}/preview").json()["rows"]
    assert [row["player_id"] for row in preview] == ["0001", "0002", "0001"]
    assert preview[1]["goals"] is None

def test_duplicate_player_scope_and_invalid_mapping_rejected(directory):
    with pytest.raises(ValueError, match="Duplicate"):
        ingest_players(PLAYER_CSV + PLAYER_CSV.splitlines()[1] + b"\n", "player.csv", "player_stats", {"player_id": "Registration"})
    with pytest.raises(ValueError, match="actual source"):
        ingest_players(PLAYER_CSV, "player.csv", "player_stats", {"player_id": "not present"})

def test_coordinate_bounds_and_xg_availability(client, directory):
    with pytest.raises(ValueError, match="invalid number"):
        ingest_shots(SHOT_CSV.replace(b"108", b"121"), "shots.csv", {})
    dataset = ingest_shots(SHOT_CSV, "shots.csv", {})
    info = client.get(f"/api/datasets/{dataset['id']}/capabilities").json()
    assert "shot_maps" in info["supported_features"]
    assert "xg" in info["supported_metrics"]
    assert info["missing_data_summary"]["shots"]["xg"] == 1

def test_real_statsbomb_subset_when_imported(client):
    datasets = client.get("/api/datasets").json()
    real = next((data for data in datasets if "World Cup 2022 (1 matches)" in data["name"]), None)
    if not real:
        pytest.skip("Optional StatsBomb 2022 final subset was not imported.")
    info = client.get(f"/api/datasets/{real['id']}/capabilities").json()
    assert info["dataset_type"] == "events"
    assert info["row_count"] == 38
    assert set(info["available_columns"]) == {"shots", "event_matches", "events", "lineups"}
    assert info["seasons"] == ["2022"]

