import csv
from collections import Counter, defaultdict
from io import StringIO

import pytest

from app import config
from app.database.connection import dataset_path, open_readonly
from app.database.ingestion import ingest, ingest_default
from app.database.queries import inspect_schema, records

def source_csv():
    path = config.RAW / "E0.csv"
    if not path.is_file():
        pytest.skip("Place the reference season at data/raw/E0.csv.")
    return path

def test_reference_raw_csv_against_fresh_ingestion(directory):
    path = source_csv()
    expected = defaultdict(Counter)
    fixtures = set()
    goals = 0
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            home, away = row["HomeTeam"], row["AwayTeam"]
            hg, ag = int(row["FTHG"]), int(row["FTAG"])
            fixtures.add((home, away))
            goals += hg + ag
            for team, scored, allowed in ((home, hg, ag), (away, ag, hg)):
                expected[team].update(played=1, goals_scored=scored, goals_conceded=allowed,
                                      goal_difference=scored - allowed, wins=int(scored > allowed),
                                      draws=int(scored == allowed), losses=int(scored < allowed),
                                      points=3 if scored > allowed else int(scored == allowed),
                                      clean_sheets=int(allowed == 0))
    assert (len(fixtures), len(expected), goals) == (380, 20, 1246)
    ingest_default(path.read_bytes())
    with open_readonly(dataset_path("epl-2324")) as con:
        assert con.execute("SELECT COUNT(*) FROM team_matches").fetchone() == (760,)
        assert con.execute("""SELECT COUNT(*) FROM (
            SELECT match_id FROM team_matches GROUP BY match_id
            HAVING COUNT(*) <> 2 OR COUNT(DISTINCT venue) <> 2
        )""").fetchone() == (0,)
        for row in records(con, "SELECT * FROM team_season_stats"):
            actual = expected.pop(row["team"])
            assert row["played"] == 38
            for key, value in actual.items():
                assert row[key] == value
            assert row["win_pct"] == pytest.approx(100 * actual["wins"] / 38)
    assert not expected

def test_reference_rejects_repeated_pair_with_380_fixtures(directory):
    path = source_csv()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        entries = list(reader)
        headers = reader.fieldnames
    entries[0]["HomeTeam"], entries[0]["AwayTeam"] = entries[1]["HomeTeam"], entries[1]["AwayTeam"]
    entries[0]["Date"] = "01/08/2023"
    output = StringIO()
    writer = csv.DictWriter(output, headers)
    writer.writeheader()
    writer.writerows(entries)
    with pytest.raises(ValueError, match="complete 2023/24 season"):
        ingest_default(output.getvalue().encode())

def test_partial_and_unpaired_values_stay_missing(directory):
    raw = b"""Date,HomeTeam,AwayTeam,FTHG,FTAG,HS,AS,HST,AST,HY,AY
2023-08-03,A,B,1,0,5,0,2,0,0,
04/08/2023,A,B,2,0,20,0,,0,,
05-08-23,A,B,3,0,   ,0,3,0,2,
TBD,A,B,,0,TBD,TBD,TBD,TBD,TBD,TBD
"""
    dataset = ingest(raw, "missing.csv")["id"]
    with open_readonly(dataset_path(dataset)) as con:
        rows = records(con, "SELECT * FROM team_season_stats ORDER BY team")
        a, b = rows
        schema = inspect_schema(con, detailed=True)
        dates = [r[0].isoformat() for r in con.execute("SELECT match_date FROM matches ORDER BY match_date").fetchall()]
    assert dates == ["2023-08-03", "2023-08-04", "2023-08-05"]
    assert a["played"] == 3
    assert a["shot_accuracy"] == 40
    assert a["shot_accuracy_coverage"] == 1
    assert a["conversion_rate"] == 12
    assert a["conversion_rate_coverage"] == 2
    assert a["shots_per_match"] == pytest.approx(12.5)
    assert a["shots_on_target_per_match"] == pytest.approx(2.5)
    assert a["yellow_cards"] == 2 and a["yellow_cards_coverage"] == 2
    assert b["yellow_cards"] is None and b["yellow_cards_coverage"] == 0
    assert b["shot_accuracy"] is None and b["conversion_rate"] is None
    assert a["home_advantage"] is None and b["home_advantage"] is None
    assert not schema["metrics"]["home_advantage"]["available"]
    assert not schema["metrics"]["corners_per_match"]["available"]
    assert schema["metrics"]["shot_accuracy"]["available"]

def test_zero_shot_denominator_does_not_make_rates_available(directory):
    dataset = ingest(b"Date,HomeTeam,AwayTeam,FTHG,FTAG,HS,AS,HST,AST\n2023-08-10,A,B,0,0,0,0,0,0\n", "zeros.csv")["id"]
    with open_readonly(dataset_path(dataset)) as con:
        schema = inspect_schema(con)
    for key in ("shot_accuracy", "conversion_rate"):
        assert schema["coverage"][f"{key}_coverage"] == 2
        assert schema["metrics"][key]["available"] is False
    assert schema["metrics"]["shots_per_match"]["available"] is True

def test_multileague_standings_and_scenarios_are_isolated(client, directory):
    from app.database.ingestion import ingest

    raw = b"""Div,Date,HomeTeam,AwayTeam,FTHG,FTAG
E0,16/08/2024,Shared Club,English Visitor,3,0
D1,16/08/2024,Shared Club,German Visitor,0,1
"""
    dataset_id = ingest(raw, "multiple-divisions.csv")["id"]
    args = {"dataset_id": dataset_id, "season": "2024/25"}
    assert client.get("/api/analytics/standings", params=args).status_code == 422
    for league, points in (("Premier League", 3), ("Bundesliga", 0)):
        scope = {**args, "competition": league}
        response = client.get("/api/analytics/standings", params=scope)
        assert response.status_code == 200, response.text
        rows = response.json()["rows"]
        assert len(rows) == 2 and all(row["competition"] == league for row in rows)
        assert next(row["points"] for row in rows if row["team"] == "Shared Club") == points
        fixtures = client.get("/api/scenarios/fixtures", params=scope)
        assert len(fixtures.json()["fixtures"]) == 1

