import base64

import pytest

from app.database.connection import dataset_path
from app.database.specialized import ingest_shots
from test_specialized import SHOT_CSV

REAL = "873057da41804b248d563f6afef51bde"
ROOT = "/api/tactics/heatmaps"


@pytest.fixture
def real_scope():
    if not dataset_path(REAL).exists():
        pytest.skip("Import the five-match StatsBomb World Cup sample.")
    return {"dataset_id": REAL, "match_id": "3869685"}


@pytest.mark.parametrize(("layer", "team", "count"), [
    ("activity", "Argentina", 2335), ("defence", "Argentina", None),
    ("pass_origin", "Argentina", None), ("pass_destination", "Argentina", None),
    ("shots", "Argentina", 20), ("xg", "Argentina", 20), ("carries", "Argentina", None),
])
def test_real_layers_render(client, real_scope, layer, team, count):
    response = client.post(ROOT + "/generate", json={**real_scope, "team": team, "layer": layer, "smoothing": 0.5})
    assert response.status_code == 200, response.text
    data = response.json()
    image, = data["visualizations"]
    assert image["event_count"] > 0
    if count is not None:
        assert image["event_count"] == count
    assert base64.b64decode(image["png"].split(",", 1)[1]).startswith(b"\x89PNG")
    assert data["sql_queries"][-1]["parameters"][0] == "3869685"
    assert all(0 <= row["x"] < 120 and 0 <= row["y"] < 80 for row in image["rows"])
    if layer == "xg":
        assert data["metrics"]["total_recorded_xg"] == pytest.approx(2.758306)


def test_player_comparison_and_analyst(client, real_scope):
    dataset = real_scope["dataset_id"]
    response = client.get(ROOT + "/options", params=real_scope)
    assert response.status_code == 200, response.text
    choices = response.json()["selections"]
    ids = [next(row["player_id"] for row in choices if name in (row["player_name"] or "")) for name in ("Messi", "Mbappé")]
    first, second = ({"match_id": "3869685", "player_id": player, "normalization": "percent"} for player in ids)
    response = client.post(ROOT + "/compare", json={"dataset_id": dataset, "first": first, "second": second})
    assert response.status_code == 200, response.text
    a, b, difference = response.json()["visualizations"]
    assert a["scale"] == b["scale"]
    assert sum(row["value"] for row in a["rows"]) == pytest.approx(100)
    assert sum(row["value"] for row in difference["rows"]) == pytest.approx(0, abs=1e-5)
    trace = client.post("/api/agent/ask", json={"dataset_id": dataset, "question": "Show the selected player's heatmap",
                        "analysis_context": {"name": "generate_player_heatmap", "arguments": first}}).json()
    assert trace["status"] == "query", trace
    assert trace["visualizations"][0]["kind"] == "density"
    assert any(step["tool"] == "generate_player_heatmap" and step["status"] == "completed" for step in trace["activity"])


def test_basic_shot_csv_empty_and_unsupported(client, directory, generic):
    shot = ingest_shots(SHOT_CSV, "heatmap.csv", {})["id"]
    scope = {"dataset_id": shot, "match_id": "m1", "layer": "shots"}
    response = client.post(ROOT + "/generate", json=scope)
    assert response.status_code == 200, response.text
    assert response.json()["metrics"]["event_count"] == 2
    empty = client.post(ROOT + "/generate", json={**scope, "start_minute": 90})
    assert empty.status_code == 200 and not empty.json()["visualizations"][0]["rows"]
    assert client.post(ROOT + "/generate", json={**scope, "half": "first"}).status_code == 422
    assert client.post(ROOT + "/zones", json={**scope, "normalization": "per90"}).status_code == 422
    assert client.get(ROOT + "/options", params={"dataset_id": generic}).status_code == 422



def test_spatial_csv_upload_and_report(client, directory):
    raw = b"""event_id,match_id,team,competition,season,event_type,minute,x,y,end_x,end_y,xg,outcome
a,fixture,Home,League,2024,Pass,3,40,20,60,20,,Complete
b,fixture,Home,League,2024,Shot,5,90,40,120,40,0.2,Saved
"""
    upload = lambda data: client.post("/api/datasets/upload/football-data", data={"kind": "spatial_events"},
                                     files={"file": ("heat.csv", data, "text/csv")})
    assert upload(raw.replace(b",90,40,", b",121,40,")).status_code == 422
    response = upload(raw)
    assert response.status_code == 201, response.text
    info = response.json()
    assert set(info["tables"]) == {"events", "shots", "passes"}
    scope = {"dataset_id": info["id"], "match_id": "fixture", "layer": "pass_destination"}
    report = client.post("/api/reports/generate", json={"analysis": {"kind": "heatmap", **scope}})
    assert report.status_code == 201, report.text
    document = client.get("/api/reports/" + report.json()["report_id"] + "/download")
    assert document.content.startswith(b"%PDF")


@pytest.mark.parametrize("mode", ["smooth", "contours", "grid"])
def test_render_modes_preserve_raw_zone_counts(client, directory, mode):
    raw = b"""event_id,match_id,team,competition,season,event_type,minute,period,x,y
a,final,Argentina,World Cup,2022,Pass,3,1,0,0
b,final,France,World Cup,2022,Pass,52,2,120,80
c,final,Argentina,World Cup,2022,Pass,108,4,81,41
d,final,France,World Cup,2022,Shot,120,5,108,40
"""
    response = client.post("/api/datasets/upload/football-data", data={"kind": "spatial_events"},
                           files={"file": ("events.csv", raw, "text/csv")})
    assert response.status_code == 201, response.text
    scope = {"dataset_id": response.json()["id"], "match_id": "final", "render_mode": mode,
             "orientation": "vertical", "smoothing": 8}
    response = client.post(ROOT + "/generate", json=scope)
    assert response.status_code == 200, response.text
    result = response.json()
    item, = result["visualizations"]
    assert item["match"] == "Argentina vs France"
    assert item["event_count"] == 3
    assert item["orientation"] == "vertical"
    assert sum(cell["value"] for cell in item["rows"]) == pytest.approx(3)
    assert [(zone["zone"], zone["events"]) for zone in item["zones"][:3]] == [
        ("Defensive third", 1), ("Middle third", 0), ("Attacking third", 2)]
    assert b"<svg" in base64.b64decode(item["svg"].split(",", 1)[1])
    if mode == "smooth":
        extra = client.post(ROOT + "/zones", json={**scope, "half": "extra"})
        assert extra.json()["metrics"]["event_count"] == 1
        shootout = client.post(ROOT + "/zones", json={**scope, "include_shootouts": True})
        assert shootout.json()["metrics"]["event_count"] == 4
