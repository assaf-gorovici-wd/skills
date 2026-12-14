"""Greedy best-fit sprint scheduler for the hs-roadmap-capacity-gantt skill.

Given a list of items (mm effort, optional early-research block, optional fixed start
or preferred-quarter window) and a per-sprint net-capacity array, assign each item a
start sprint and span so that per-sprint demand stays within capacity where possible.

This turns the "iterate in the Python script until it fits" guidance into something
repeatable: place the highest-priority / largest items first, honor any explicit user
placement, and stretch spans to flatten load across the holiday dip. It is a heuristic,
not an optimizer - it reports the residual overflow so the manager can adjust the plan
(cut scope, raise capacity, or hand-place an item) when a period genuinely can't fit.

Run directly (``python schedule_fit.py``) to execute the self-test.
"""

from __future__ import annotations

from dataclasses import dataclass

# 1 person for 1 sprint = 0.5 MM; a research block is 0.2 MM by default.
DEFAULT_RESEARCH_MM = 0.2
# overflow smaller than this (rounding noise) counts as "fits".
FIT_EPS = 0.02


@dataclass
class Item:
    """One schedulable initiative.

    ``fixed_start`` honors explicit user placement (must start sprint N). ``quarter`` is
    an inclusive ``(earliest_start, latest_start)`` window for the start sprint when the
    item belongs to a quarter but is otherwise flexible. ``research_mm`` attaches an
    early-research block in the sprint *before* the item ramps up (0 to disable).
    """

    name: str
    mm: float
    rank: int = 2
    min_span: int = 1
    max_span: int | None = None
    fixed_start: int | None = None
    quarter: tuple[int, int] | None = None
    research_mm: float = 0.0


@dataclass
class Placement:
    """Where the scheduler put an item: ``start``/``span`` plus optional research sprint."""

    name: str
    start: int
    span: int
    research_start: int | None = None


def _candidate_starts(item: Item, n: int) -> range:
    if item.fixed_start is not None:
        return range(item.fixed_start, item.fixed_start + 1)
    if item.quarter is not None:
        lo, hi = item.quarter
        return range(max(0, lo), min(n - 1, hi) + 1)
    return range(0, n)


def _candidate_spans(item: Item, start: int, n: int) -> range:
    hi = item.max_span if item.max_span is not None else n
    hi = min(hi, n - start)
    lo = min(item.min_span, hi)
    return range(lo, hi + 1)


def _placement_cost(
    demand: list[float],
    capacity: list[float],
    start: int,
    span: int,
    mm: float,
    research_mm: float,
) -> tuple[float, float]:
    """Return ``(peak_utilization, total_overflow)`` if item were placed at (start, span).

    Best-fit ranks candidates by the *peak utilization* (max demand/capacity across all
    sprints) they leave behind, then by total overflow. Minimizing peak utilization is
    what makes the scheduler spread work: stretching an item over more sprints lowers its
    per-sprint load and the peak, so a wide span beats cramming the same MM into one tight
    sprint even when both technically fit - and it keeps headroom for later items.
    """
    trial = list(demand)
    per = mm / span
    for k in range(span):
        trial[start + k] += per
    if research_mm and start > 0:
        trial[start - 1] += research_mm
    peak_util = 0.0
    total_over = 0.0
    for i, load in enumerate(trial):
        peak_util = max(peak_util, load / max(capacity[i], 1e-9))
        over = load - capacity[i]
        if over > FIT_EPS:
            total_over += over
    return peak_util, total_over


def schedule(
    items: list[Item], capacity: list[float]
) -> tuple[list[Placement], list[float]]:
    """Place every item and return ``(placements, demand)``.

    ``demand`` is the resulting per-sprint load (including research blocks). Items are
    placed greedily: fixed placements first, then by rank (1 = highest) and larger effort
    first, since the big rocks are hardest to fit and should claim capacity early.
    """
    n = len(capacity)
    demand = [0.0] * n
    placements: list[Placement] = []

    order = sorted(
        items,
        key=lambda it: (it.fixed_start is None, it.rank, -it.mm),
    )

    for item in order:
        best: tuple[float, float, int, int] | None = (
            None  # (peak_util, total, start, -span)
        )
        for start in _candidate_starts(item, n):
            for span in _candidate_spans(item, start, n):
                peak_util, total = _placement_cost(
                    demand, capacity, start, span, item.mm, item.research_mm
                )
                # tie-break: earlier start, then wider span (more spread).
                key = (round(peak_util, 4), round(total, 4), start, -span)
                if best is None or key < best:
                    best = key
                    best_start, best_span = start, span
        research_start = best_start - 1 if item.research_mm and best_start > 0 else None
        per = item.mm / best_span
        for k in range(best_span):
            demand[best_start + k] += per
        if research_start is not None:
            demand[research_start] += item.research_mm
        placements.append(Placement(item.name, best_start, best_span, research_start))

    placements.sort(key=lambda p: (p.start, p.name))
    return placements, demand


def residual_overflow(
    demand: list[float], capacity: list[float]
) -> list[tuple[int, float]]:
    """Return ``(sprint_index, overflow_mm)`` for every sprint whose demand exceeds capacity."""
    return [
        (i, round(demand[i] - capacity[i], 2))
        for i in range(len(capacity))
        if demand[i] - capacity[i] > FIT_EPS
    ]


def _self_test() -> None:
    # A tight little plan: two big rocks, a fixed-start item, one quarter-bound item.
    capacity = [1.8, 1.5, 2.2, 1.6, 1.8, 2.5, 2.5, 2.6, 2.8, 2.8]
    items = [
        Item("Big migration", mm=2.0, rank=1, min_span=3, max_span=5, research_mm=0.2),
        Item("Onboarding", mm=1.5, rank=1, min_span=2, max_span=4, research_mm=0.2),
        Item("Must-start S1", mm=0.5, rank=2, fixed_start=0, max_span=2),
        Item("Q2 item", mm=1.0, rank=2, quarter=(4, 6), min_span=2, max_span=3),
        Item("Low prio", mm=1.0, rank=3, min_span=2, max_span=4),
    ]
    placements, demand = schedule(items, capacity)

    by_name = {p.name: p for p in placements}
    # fixed placement honored.
    assert by_name["Must-start S1"].start == 0, by_name["Must-start S1"]
    # quarter window honored.
    assert 4 <= by_name["Q2 item"].start <= 6, by_name["Q2 item"]
    # research block sits in the sprint before ramp-up.
    big = by_name["Big migration"]
    assert big.research_start == big.start - 1, big

    over = residual_overflow(demand, capacity)
    print("Placements:")
    for p in placements:
        rs = "" if p.research_start is None else f", research S{p.research_start + 1}"
        print(f"  {p.name:16s} start S{p.start + 1} span {p.span}{rs}")
    print("Per-sprint demand:", [round(d, 2) for d in demand])
    print("Residual overflow:", over if over else "none - plan fits")
    assert not over, f"self-test plan should fit, got overflow {over}"
    print("\nself-test passed")


if __name__ == "__main__":
    _self_test()
