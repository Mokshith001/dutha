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
    cost_gbp: Optional[float] = None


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
    travel_cost_gbp: Optional[float] = None  # return trip; the sum of travel_legs if all are costed
    travel_legs: list[TravelLeg] = Field(default_factory=list)
    cost_notes: Optional[str] = None
    what_you_gain: list[str] = Field(default_factory=list)
    who_you_will_meet: Optional[str] = None
    fit_score: int = 0  # 0-100
    why_it_fits: Optional[str] = None
    networking_tip: Optional[str] = None

    # Filled in locally after the agent returns
    fits_schedule: Optional[bool] = None
    within_budget: Optional[bool] = None

    @model_validator(mode="after")
    def _travel_from_legs(self) -> "Event":
        if self.travel_legs and all(leg.cost_gbp is not None for leg in self.travel_legs):
            self.travel_cost_gbp = round(sum(leg.cost_gbp for leg in self.travel_legs), 2)
        return self

    @property
    def total_cost_gbp(self) -> Optional[float]:
        if self.ticket_cost_gbp is None and self.travel_cost_gbp is None:
            return None
        return (self.ticket_cost_gbp or 0.0) + (self.travel_cost_gbp or 0.0)
