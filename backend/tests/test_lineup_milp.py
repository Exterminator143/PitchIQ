from collections import Counter
from decimal import Decimal

import pytest

from app.lineup_solver import solve_assignment
from app.routes.scouting import FORMATIONS


def test_lineup_uses_recorded_minutes_without_faking_defensive_metrics(client, directory):
    from app.database.specialized import ingest_players

    header = "player_id,player_name,team,competition,season,position,secondary_positions,minutes,goals,assists,key_passes"
    lines = [header]
    for position, count in (("GK", 2), ("DEF", 5), ("MID", 3), ("FWD", 3)):
        for number in range(count):
            player = f"{position}-{number}"
            lines.append(f"{player},{player},Club,League,2024,{position},,{900 + number * 90},{number},{number},{number + 1}")
    lines.append("mixed,Mixed Player,Club,League,2024,DEF,FWD,2000,0,0,0")
    dataset = ingest_players("\n".join(lines).encode(), "players.csv", "player_stats", {})["id"]
    body = {"dataset_id": dataset, "competition": "League", "season": "2024"}
    response = client.post("/api/lineups/optimize", json=body)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["lineup_status"] == "optimal"
    assert len({row["player_id"] for row in result["rows"]}) == 11
    by_slot = {row["slot"]: row for row in result["rows"]}
    fallback = [row for row in result["rows"] if row["slot"].startswith(("GK", "DEF"))]
    assert by_slot["GK"]["player_id"] == "GK-1"
    assert len(fallback) == result["metrics"]["minutes_fallback_players"] == 5
    assert all(row["player_id"] != "mixed" for row in fallback)
    assert all(row["performance_score"] is None and row["selection_basis"] == "Recorded minutes"
               and not result["radars"][row["player_id"]] for row in fallback)
    strict = client.post("/api/lineups/optimize", json={**body, "allow_minutes_fallback": False}).json()
    assert strict["lineup_status"] == "infeasible"
    assert len(strict["rows"]) == 6


@pytest.mark.parametrize("formation", FORMATIONS)
def test_large_pool_with_budget_and_locked_player(formation):
    counts = (1, *FORMATIONS[formation])
    slots = [group if group == "GK" else f"{group}{index + 1}"
             for group, count in zip(("GK", "DEF", "MID", "FWD"), counts) for index in range(count)]
    candidates = {}
    for group in ("GK", "DEF", "MID", "FWD"):
        for index in range(1000):
            identity = f"{group}-{index}"
            candidates[identity] = ({}, {group: {"score": (index % 101)}}, Decimal(1 + index % 3))
    choices, status = solve_assignment(candidates, slots, {"GK": "GK-0"}, Decimal(14))
    assert status in {"optimal", "feasible"}
    assert len(choices) == len({identity for _, identity, _ in choices}) == 11
    assert ("GK", "GK-0", 0) in choices
    assert Counter(slot.rstrip("0123456789") for slot, _, _ in choices) == dict(zip(("GK", "DEF", "MID", "FWD"), counts))
    assert all(slot.startswith(identity.split("-")[0]) for slot, identity, _ in choices)
    assert sum(candidates[identity][2] for _, identity, _ in choices) <= 14


def test_cardinality_beats_score_and_one_player_cannot_fill_two_slots():
    candidates = {
        "two_roles": ({}, {"DEF": {"score": 100}, "MID": {"score": 100}}, Decimal(5)),
        "defender": ({}, {"DEF": {"score": 0}}, Decimal(1)),
        "midfielder": ({}, {"MID": {"score": 1}}, Decimal(1)),
    }
    rows, status = solve_assignment(candidates, ["DEF1", "MID1", "FWD1"], {}, Decimal(2))
    assert status == "optimal"
    assert {(slot, identity) for slot, identity, _ in rows} == {("DEF1", "defender"), ("MID1", "midfielder")}


def test_timeout_preserves_feasible_incumbent_without_claiming_optimality(monkeypatch):
    from types import SimpleNamespace
    import scipy.optimize

    def timed_out(*args, **kwargs):
        assert kwargs["options"]["time_limit"] == 5
        return SimpleNamespace(status=1, x=[1])

    monkeypatch.setattr(scipy.optimize, "milp", timed_out)
    choices, status = solve_assignment(
        {"player": ({}, {"GK": {"score": 90}}, Decimal(1))}, ["GK", "DEF1"], {}, Decimal(1))
    assert choices == [("GK", "player", 90)]
    assert status == "feasible"
