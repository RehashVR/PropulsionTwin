"""Pareto frontier computation for multi-objective optimization."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from propulsiontwin.optimization.optimizer import Candidate


class HasObjectives(Protocol):
    """Protocol for objects with objectives attribute."""
    objectives: Any


def dominates(a: HasObjectives, b: HasObjectives) -> bool:
    """Check if candidate a dominates candidate b.

    For our problem: maximize thrust, minimize TSFC.
    a dominates b if:
    - a.thrust >= b.thrust AND a.tsfc <= b.tsfc
    - AND at least one is strictly better

    Parameters
    ----------
    a : HasObjectives
        First candidate.
    b : HasObjectives
        Second candidate.

    Returns
    -------
    bool
        True if a dominates b.
    """
    if a.objectives.thrust is None or b.objectives.thrust is None:
        return False
    if a.objectives.tsfc is None or b.objectives.tsfc is None:
        return False

    thrust_better = a.objectives.thrust >= b.objectives.thrust
    tsfc_better = a.objectives.tsfc <= b.objectives.tsfc
    strictly_better = (a.objectives.thrust > b.objectives.thrust) or \
                      (a.objectives.tsfc < b.objectives.tsfc)

    return thrust_better and tsfc_better and strictly_better


def pareto_rank(candidates: list[HasObjectives]) -> list[int]:
    """Compute Pareto rank (front number) for each candidate.

    Rank 0 = Pareto optimal (non-dominated).
    Rank 1 = dominated only by rank 0, etc.

    Parameters
    ----------
    candidates : list[HasObjectives]
        List of candidates to rank.

    Returns
    -------
    list[int]
        Rank for each candidate (0 = Pareto optimal).
    """
    n = len(candidates)
    if n == 0:
        return []

    # Initialize ranks
    ranks = [0] * n
    dominated_counts = [0] * n
    dominates_list = [[] for _ in range(n)]

    # Compare all pairs
    for i in range(n):
        for j in range(i + 1, n):
            a = candidates[i]
            b = candidates[j]

            if dominates(a, b):
                dominates_list[i].append(j)
                dominated_counts[j] += 1
            elif dominates(b, a):
                dominates_list[j].append(i)
                dominated_counts[i] += 1

    # Assign ranks using non-dominated sorting
    current_front = [i for i in range(n) if dominated_counts[i] == 0]
    rank = 0

    while current_front:
        next_front = []
        for i in current_front:
            ranks[i] = rank
            for j in dominates_list[i]:
                dominated_counts[j] -= 1
                if dominated_counts[j] == 0:
                    next_front.append(j)
        current_front = next_front
        rank += 1

    return ranks


def pareto_frontier(candidates: list[HasObjectives]) -> list[HasObjectives]:
    """Extract the Pareto-optimal (non-dominated) candidates.

    Parameters
    ----------
    candidates : list[HasObjectives]
        List of feasible candidates.

    Returns
    -------
    list[HasObjectives]
        Candidates on the Pareto frontier (rank 0).
    """
    if not candidates:
        return []

    ranks = pareto_rank(candidates)
    return [c for c, r in zip(candidates, ranks) if r == 0]


def pareto_frontier_objectives(
    thrust_values: list[float],
    tsfc_values: list[float],
) -> list[int]:
    """Compute Pareto frontier indices for raw objective arrays.

    Parameters
    ----------
    thrust_values : list[float]
        Thrust values (to maximize).
    tsfc_values : list[float]
        TSFC values (to minimize).

    Returns
    -------
    list[int]
        Indices of points on Pareto frontier.
    """
    n = len(thrust_values)
    if n == 0:
        return []

    # Simple O(n^2) check for 2 objectives
    pareto_indices = []

    for i in range(n):
        is_dominated = False
        for j in range(n):
            if i == j:
                continue
            # j dominates i if thrust_j >= thrust_i and tsfc_j <= tsfc_i
            # with at least one strict
            if (thrust_values[j] >= thrust_values[i] and
                tsfc_values[j] <= tsfc_values[i] and
                (thrust_values[j] > thrust_values[i] or
                 tsfc_values[j] < tsfc_values[i])):
                is_dominated = True
                break
        if not is_dominated:
            pareto_indices.append(i)

    return pareto_indices


def sort_pareto_frontier(
    candidates: list,
    thrust_key: str = 'thrust',
    tsfc_key: str = 'tsfc',
) -> list:
    """Sort Pareto frontier by thrust (ascending) for plotting.

    Parameters
    ----------
    candidates : list
        Pareto-optimal candidates.
    thrust_key : str
        Attribute name for thrust.
    tsfc_key : str
        Attribute name for TSFC.

    Returns
    -------
    list
        Candidates sorted by thrust ascending.
    """
    return sorted(candidates, key=lambda c: getattr(c, thrust_key, 0))