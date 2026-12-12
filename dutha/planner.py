"""'Best plan': the set of events with the highest total fit score that
don't clash with each other, fit the user's free time and stay within a budget.

Pure Python, no API calls. Events are sorted by start time and searched with
branch and bound, which is exact and fast for the 5-20 events a search returns.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from .models import Event

DEFAULT_LENGTH = timedelta(hours=2)  # when an event has no end time
EPS = 1e-9


def window(e: Event) -> tuple[datetime, datetime]:
    """(start, end) as naive datetimes. Caller must check e.start is set."""
    start = e.start.replace(tzinfo=None)
    end = (e.end or e.start + DEFAULT_LENGTH).replace(tzinfo=None)
    return start, max(end, start)


def clashes(a: Event, b: Event) -> bool:
    """True if the two events overlap in time. Back-to-back (end == start) is fine."""
    a0, a1 = window(a)
    b0, b1 = window(b)
    return a0 < b1 and b0 < a1


def known_cost(e: Event) -> float:
    """Ticket plus the HIGH end of the travel estimate, to be safe."""
    return e.total_max


def cost_unknown(e: Event) -> bool:
    return e.ticket_cost_gbp is None or e.travel_cost_gbp is None


@dataclass
class Plan:
    events: list[Event] = field(default_factory=list)  # in date order
    excluded: list[tuple[Event, str]] = field(default_factory=list)  # (event, reason)

    @property
    def total_fit(self) -> int:
        return sum(e.fit_score for e in self.events)

    @property
    def total_cost(self) -> float:
        """Known costs only; see unknown_cost_events."""
        return sum(known_cost(e) for e in self.events)

    @property
    def unknown_cost_events(self) -> list[Event]:
        return [e for e in self.events if cost_unknown(e)]


def best_plan(events: list[Event], budget: float, only_free_time: bool = True,
              include_unknown_cost: bool = True) -> Plan:
    """Choose non-clashing events with the highest total fit score within budget.

    only_free_time: keep only events whose fits_schedule is True (set by schedule.annotate).
    include_unknown_cost: keep events with an unknown ticket/travel cost, counting the
        unknown part as £0; otherwise leave them out.
    Ties on total fit go to the cheaper plan, then the one with fewer events.
    """
    plan = Plan()
    candidates: list[Event] = []
    for e in events:
        if e.start is None:
            plan.excluded.append((e, "No date"))
        elif only_free_time and e.fits_schedule is not True:
            plan.excluded.append((e, "Outside your free time"))
        elif cost_unknown(e) and not include_unknown_cost:
            plan.excluded.append((e, "Cost unknown"))
        elif known_cost(e) > budget + EPS:
            plan.excluded.append((e, f"Costs £{known_cost(e):.2f} on its own, over budget"))
        elif e.fit_score <= 0:
            plan.excluded.append((e, "Fit score is 0"))
        else:
            candidates.append(e)

    candidates.sort(key=lambda e: (window(e)[0], window(e)[1], -e.fit_score))
    n = len(candidates)
    # suffix[i] = total fit of candidates[i:], an upper bound for what's left to gain
    suffix = [0] * (n + 1)
    for i in range(n - 1, -1, -1):
        suffix[i] = suffix[i + 1] + candidates[i].fit_score

    best: dict = {"key": (0, 0.0, 0), "chosen": []}  # key: (fit, -cost, -count)
    chosen: list[int] = []

    def search(i: int, fit: int, cost: float, busy_until: Optional[datetime]) -> None:
        key = (fit, -round(cost, 6), -len(chosen))
        if key > best["key"]:
            best["key"], best["chosen"] = key, list(chosen)
        if i == n or fit + suffix[i] < best["key"][0]:
            return  # nothing left, or can't beat the best even taking everything
        e = candidates[i]
        start, end = window(e)
        c = known_cost(e)
        # Sorted by start, so non-clashing with all chosen <=> starts after the latest end.
        if (busy_until is None or start >= busy_until) and cost + c <= budget + EPS:
            chosen.append(i)
            search(i + 1, fit + e.fit_score, cost + c, end if busy_until is None else max(busy_until, end))
            chosen.pop()
        search(i + 1, fit, cost, busy_until)

    search(0, 0, 0.0, None)
    picked = set(best["chosen"])
    plan.events = [candidates[i] for i in sorted(picked)]
    for i, e in enumerate(candidates):
        if i not in picked:
            plan.excluded.append((e, _why_not(e, plan.events, budget)))
    return plan


def _why_not(e: Event, picked: list[Event], budget: float) -> str:
    clash = next((p for p in picked if clashes(e, p)), None)
    if clash is not None:
        return f"Clashes with {clash.name}"
    total = sum(known_cost(p) for p in picked) + known_cost(e)
    if total > budget + EPS:
        return "Would take the plan over budget"
    return "A better combination was found without it"
