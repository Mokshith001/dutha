"""Checks for dutha.planner (pure Python, no browser or API).

Run from the project root:  python tests/test_planner.py
"""
from __future__ import annotations

import itertools
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dutha.models import Event  # noqa: E402
from dutha.planner import best_plan, clashes, known_cost  # noqa: E402

BASE = datetime(2026, 12, 14, 9, 0)


def ev(name, day, hour, hours=2, fit=50, ticket=0.0, travel=0.0, fits=True, end=True) -> Event:
    start = BASE + timedelta(days=day, hours=hour - 9)
    return Event(name=name, start=start, end=start + timedelta(hours=hours) if end else None,
                 fit_score=fit, ticket_cost_gbp=ticket, travel_cost_gbp=travel, fits_schedule=fits)


failed = False


def check(cond: bool, msg: str) -> None:
    global failed
    print(("PASS " if cond else "FAIL ") + msg)
    failed |= not cond


def names(plan) -> list[str]:
    return [e.name for e in plan.events]


# Basics
check(best_plan([], 50).events == [], "no events -> empty plan")
p = best_plan([ev("A", 0, 18), ev("B", 1, 18)], 50)
check(names(p) == ["A", "B"], "two separate events -> both")
check(p.total_fit == 100 and p.total_cost == 0, "totals add up")

# Clashes
p = best_plan([ev("A", 0, 18, fit=60), ev("B", 0, 19, fit=70)], 50)
check(names(p) == ["B"], "overlapping pair -> keeps the higher fit")
check(any("Clashes with B" in r for _, r in p.excluded), "clash reason reported")
p = best_plan([ev("A", 0, 18, hours=1), ev("B", 0, 19)], 50)
check(names(p) == ["A", "B"], "back-to-back events don't clash")
p = best_plan([ev("Big", 0, 10, hours=10, fit=90), ev("X", 0, 11, fit=50), ev("Y", 0, 15, fit=50)], 50)
check(names(p) == ["X", "Y"], "two smaller events beat one long one when their sum is higher")
p = best_plan([ev("A", 0, 18, end=False), ev("B", 0, 19)], 50)
check(len(p.events) == 1, "missing end time counts as 2 hours")

# Budget
p = best_plan([ev("A", 0, 18, fit=80, ticket=15), ev("B", 1, 18, fit=50, travel=10),
               ev("C", 2, 18, fit=45, travel=10)], 20)
check(names(p) == ["B", "C"] and p.total_cost == 20, "budget: two cheaper events beat one dear one")
p = best_plan([ev("A", 0, 18, ticket=30)], 20)
check(p.events == [] and "over budget" in p.excluded[0][1], "event over budget on its own is excluded")
p = best_plan([ev("A", 0, 18, ticket=10), ev("B", 1, 18, ticket=10)], 20)
check(len(p.events) == 2, "exactly on budget is allowed")
p = best_plan([ev("A", 0, 18, fit=50, ticket=10), ev("B", 1, 18, fit=50, ticket=0)], 0)
check(names(p) == ["B"], "budget 0 -> only free events")

# Ties
p = best_plan([ev("Dear", 0, 18, fit=60, ticket=10), ev("Cheap", 0, 18, fit=60, ticket=2)], 50)
check(names(p) == ["Cheap"], "equal fit -> cheaper plan")

# Free time and unknown costs
p = best_plan([ev("A", 0, 18, fits=False), ev("B", 1, 18)], 50)
check(names(p) == ["B"], "only_free_time drops events outside free time")
check(p.excluded[0][1] == "Outside your free time", "free time reason reported")
check(names(best_plan([ev("A", 0, 18, fits=False)], 50, only_free_time=False)) == ["A"],
      "only_free_time=False keeps them")
unknown = ev("U", 0, 18, ticket=None, travel=12)
p = best_plan([unknown], 20)
check(names(p) == ["U"] and p.total_cost == 12 and p.unknown_cost_events == [unknown],
      "unknown ticket counted as £0 and flagged")
p = best_plan([unknown], 20, include_unknown_cost=False)
check(p.events == [] and p.excluded[0][1] == "Cost unknown", "include_unknown_cost=False excludes it")
check(best_plan([Event(name="NoDate", fit_score=90)], 50).excluded[0][1] == "No date", "no date excluded")

# Exactness: compare with brute force on random cases
rng = random.Random(7)
mismatches = 0
for trial in range(300):
    evs = [ev(f"E{i}", rng.randint(0, 3), rng.randint(9, 20), hours=rng.choice([1, 2, 3, 5]),
              fit=rng.randint(1, 100), ticket=rng.choice([0, 0, 5, 12.5, None]), travel=rng.choice([0, 8, 15]))
           for i in range(rng.randint(1, 9))]
    budget = rng.choice([0, 10, 20, 35, 60])
    got = best_plan(evs, budget)
    best_fit = 0
    for r in range(len(evs) + 1):
        for combo in itertools.combinations(evs, r):
            if sum(known_cost(e) for e in combo) <= budget + 1e-9 and \
               not any(clashes(a, b) for a, b in itertools.combinations(combo, 2)):
                best_fit = max(best_fit, sum(e.fit_score for e in combo))
    ok_plan = (got.total_cost <= budget + 1e-9 and
               not any(clashes(a, b) for a, b in itertools.combinations(got.events, 2)))
    if got.total_fit != best_fit or not ok_plan:
        mismatches += 1
check(mismatches == 0, f"matches brute force on 300 random cases ({mismatches} mismatches)")

print("\nAll checks passed." if not failed else "\nSome checks FAILED.")
raise SystemExit(1 if failed else 0)
