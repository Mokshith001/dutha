"""Data models for Dutha."""
from __future__ import annotations

from datetime import date, datetime, time
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


EVENT_TYPES = ["Workshops", "Meetups", "Talks & panels", "Career fairs", "Hackathons",
               "Networking socials", "Conferences", "Online webinars"]


class TimeWindow(BaseModel):
    """A weekly free-time window, e.g. Saturday 10:00-18:00."""
    weekday: int  # 0 = Monday ... 6 = Sunday
    start: time
    end: time


class UserProfile(BaseModel):
    city: str  # what the user sees, e.g. "Hatfield, Hertfordshire" or a typed town
    # From the postcode lookup (dutha/location.py), when there was one. Never the
    # postcode itself: only the area name and lat/long are sent to Claude.
    town: Optional[str] = None
    district: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    max_travel: str = "within 1 hour by train"
    start_date: date
    end_date: date
    free_windows: list[TimeWindow] = Field(default_factory=list)
    interests: list[str] = Field(default_factory=list)
    goals: list[str] = Field(default_factory=list)
    event_types: list[str] = Field(default_factory=lambda: list(EVENT_TYPES))
    max_budget_gbp: float = 0.0
    about_me: str = ""
    status: str = ""  # Student, Working professional, Job seeker, Career changer, Other
    field: str = ""  # course for students, field or industry for everyone else


class TravelLeg(BaseModel):
    """One part of the public transport route, costed for the RETURN journey."""
    model_config = ConfigDict(populate_by_name=True)

    mode: str = ""  # bus, train, tube, tram, coach, walk...
    from_: str = Field(default="", alias="from")
    to: str = ""
    # RETURN fare range: cheapest realistic (off-peak, railcard if a student) to
    # standard/peak. cost_gbp is the midpoint (kept so older data still loads).
    cost_min: Optional[float] = None
    cost_max: Optional[float] = None
    cost_gbp: Optional[float] = None

    @model_validator(mode="after")
    def _fill_range(self) -> "TravelLeg":
        lo, hi = self.cost_min, self.cost_max
        if lo is None and hi is None:
            lo = hi = self.cost_gbp
        elif lo is None or hi is None:
            lo = hi = lo if lo is not None else hi
        if lo is not None and hi is not None:
            lo, hi = min(lo, hi), max(lo, hi)
            self.cost_min, self.cost_max = lo, hi
            self.cost_gbp = round((lo + hi) / 2, 2)
        return self


class Event(BaseModel):
    name: str
    organiser: Optional[str] = None
    start: Optional[datetime] = None
    end: Optional[datetime] = None
    location: Optional[str] = None
    event_type: Optional[str] = None  # one of EVENT_TYPES, ideally
    format: Optional[str] = None  # in-person / online / hybrid
    url: Optional[str] = None
    ticket_cost_gbp: Optional[float] = None
    travel_cost_gbp: Optional[float] = None  # return trip; midpoint of the range below
    travel_cost_min: Optional[float] = None  # sums of the legs' ranges when all are costed
    travel_cost_max: Optional[float] = None
    travel_legs: list[TravelLeg] = Field(default_factory=list)
    cost_notes: Optional[str] = None
    what_you_gain: list[str] = Field(default_factory=list)
    who_you_will_meet: Optional[str] = None
    fit_score: int = 0  # 0-100
    why_it_fits: Optional[str] = None
    networking_tip: Optional[str] = None

    # Filled in locally after the agent returns
    fits_schedule: Optional[bool] = None
    within_budget: Optional[bool] = None  # True only if the HIGH end fits
    may_be_over_budget: bool = False  # low end fits, high end doesn't

    @model_validator(mode="after")
    def _travel_from_legs(self) -> "Event":
        if self.travel_legs and all(leg.cost_min is not None for leg in self.travel_legs):
            self.travel_cost_min = round(sum(leg.cost_min for leg in self.travel_legs), 2)
            self.travel_cost_max = round(sum(leg.cost_max for leg in self.travel_legs), 2)
        elif self.travel_cost_min is None and self.travel_cost_max is None:
            self.travel_cost_min = self.travel_cost_max = self.travel_cost_gbp
        elif self.travel_cost_min is None or self.travel_cost_max is None:
            self.travel_cost_min = self.travel_cost_max = (
                self.travel_cost_min if self.travel_cost_min is not None else self.travel_cost_max)
        if self.travel_cost_min is not None:
            if self.travel_cost_min > self.travel_cost_max:
                self.travel_cost_min, self.travel_cost_max = self.travel_cost_max, self.travel_cost_min
            self.travel_cost_gbp = round((self.travel_cost_min + self.travel_cost_max) / 2, 2)
        return self

    @property
    def total_min(self) -> float:
        """Known costs at the low end (unknown parts count as 0)."""
        return (self.ticket_cost_gbp or 0.0) + (self.travel_cost_min or 0.0)

    @property
    def total_max(self) -> float:
        """Known costs at the high end (unknown parts count as 0)."""
        return (self.ticket_cost_gbp or 0.0) + (self.travel_cost_max or 0.0)

    @property
    def total_cost_gbp(self) -> Optional[float]:
        if self.ticket_cost_gbp is None and self.travel_cost_gbp is None:
            return None
        return (self.ticket_cost_gbp or 0.0) + (self.travel_cost_gbp or 0.0)
