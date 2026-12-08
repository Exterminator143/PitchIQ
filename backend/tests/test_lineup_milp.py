from collections import Counter
from decimal import Decimal

import pytest

from app.lineup_solver import solve_assignment
from app.routes.scouting import FORMATIONS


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
