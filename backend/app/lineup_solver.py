"""Sparse binary assignment with a shared, bounded HiGHS worker."""
from threading import Lock

from fastapi import HTTPException

LOCK = Lock()
TIME_LIMIT = 5


def solve_assignment(candidates, slots, locks, budget):
    from collections import Counter

    fixed = [(slot, identity, candidates[identity][1][slot.rstrip("0123456789")]["score"])
             for slot, identity in locks.items()]
    locked = set(locks.values())
    free = [slot for slot in slots if slot not in locks]
    groups = Counter(slot.rstrip("0123456789") for slot in free)
    remaining = None if budget is None else budget - sum(candidates[identity][2] for identity in locked)
    edges = [(identity, group, details["score"], cost)
             for identity, (_, profiles, cost) in candidates.items() if identity not in locked
             for group, details in profiles.items() if group in groups and (remaining is None or cost <= remaining)]
    if not edges:
        return fixed, "optimal"
    if not LOCK.acquire(blocking=False):
        raise HTTPException(503, "Another lineup is optimizing. Try again shortly.")
    try:
        import numpy as np
        from scipy.optimize import Bounds, LinearConstraint, milp
        from scipy.sparse import coo_matrix

        identities = {identity: i for i, identity in enumerate(dict.fromkeys(edge[0] for edge in edges))}
        offset = len(identities)
        group_rows = {group: offset + i for i, group in enumerate(groups)}
        row_index, col_index, values = [], [], []
        for column, (identity, group, _, cost) in enumerate(edges):
            row_index.extend((identities[identity], group_rows[group]))
            col_index.extend((column, column))
            values.extend((1, 1))
            if remaining is not None and remaining > 0:
                row_index.append(offset + len(groups))
                col_index.append(column)
                values.append(float(cost))
        upper = [1] * offset + list(groups.values())
        if remaining is not None and remaining > 0:
            upper.append(float(remaining))
        matrix = coo_matrix((values, (row_index, col_index)), shape=(len(upper), len(edges))).tocsc()
        # One extra player outweighs the largest possible difference in positional score.
        objective = -np.array([1101 + edge[2] for edge in edges])
        import warnings
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Unrecognized options detected.*", category=RuntimeWarning)
            result = milp(objective, integrality=np.ones(len(edges)), bounds=Bounds(0, 1),
                          constraints=LinearConstraint(matrix, 0, upper),
                          options={"time_limit": TIME_LIMIT, "mip_rel_gap": 0, "threads": 1})
        picked = [] if result.x is None else [edge for edge, value in zip(edges, result.x) if value > .5]
        usage = Counter(edge[1] for edge in picked)
        if (len({edge[0] for edge in picked}) != len(picked)
                or any(n > groups[group] for group, n in usage.items())
                or (remaining is not None and sum(edge[3] for edge in picked) > remaining)):
            return fixed, "feasible" if fixed else "no_solution"
        available = {group: iter([slot for slot in free if slot.rstrip("0123456789") == group])
                     for group in groups}
        return fixed + [(next(available[group]), identity, score) for identity, group, score, _ in picked], (
            "optimal" if result.status == 0 else "feasible" if picked or fixed else "no_solution")
    finally:
        LOCK.release()
