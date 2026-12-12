"""'Prep me': a short briefing to get ready for one event."""
from __future__ import annotations

import json
from typing import Optional

import anthropic
from pydantic import BaseModel, Field

from .agent import DEFAULT_MODEL
from .models import Event
from .profile import RegistrationProfile


class PrepPack(BaseModel):
    intro: str = Field(description="A 30-second spoken intro (about 60-80 words), first person")
    questions: list[str] = Field(description="Exactly 3 smart questions to ask people there")
    who_to_look_for: str = Field(description="Who to seek out at this event and why")
    research: str = Field(description="One specific thing to research beforehand")


SYSTEM = """You help someone get ready for a networking event. Their profile says whether
they are a student, working professional, job seeker or career changer, and their course
or field: pitch everything to that (a student asks about internships and grad roles, a
professional about peers and partners, a job seeker about hiring, a career changer about
moving into the field). Use only the facts in their profile and the event details: never
invent experience, projects, employers or achievements. Write in plain, natural British
English.

- intro: a 30-second spoken introduction (60-80 words) in the first person, tailored
  to this event: who they are, what they're into, and what they hope to get from it.
- questions: exactly 3 specific, open questions they could ask speakers or attendees
  at THIS event (not generic ones like "what do you do?").
- who_to_look_for: the kinds of people to seek out there and why, in 1-3 sentences.
- research: one concrete thing to look up beforehand (a speaker, sponsor, the
  organiser, a topic), in 1-2 sentences.
"""


def _event_facts(e: Event) -> dict:
    return {"name": e.name, "organiser": e.organiser, "type": e.event_type, "format": e.format,
            "when": e.start.isoformat() if e.start else None, "location": e.location,
            "what_you_gain": e.what_you_gain, "who_you_will_meet": e.who_you_will_meet,
            "why_it_fits": e.why_it_fits, "url": e.url}


def _profile_facts(p: RegistrationProfile) -> dict:
    return p.facts(exclude=("email", "phone"))


def prep_with_claude(event: Event, profile: RegistrationProfile, api_key: str,
                     model: Optional[str] = None) -> PrepPack:
    client = anthropic.Anthropic(api_key=api_key)
    payload = {"event": _event_facts(event), "profile": _profile_facts(profile)}
    response = client.messages.parse(
        model=model or DEFAULT_MODEL,
        max_tokens=4000,
        system=SYSTEM,
        messages=[{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
        output_format=PrepPack,
    )
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise RuntimeError("Claude did not return a prep pack.")
    pack = response.parsed_output
    pack.questions = pack.questions[:3]
    return pack


def make_prep(event: Event, profile: RegistrationProfile, api_key: str,
              model: Optional[str] = None) -> PrepPack:
    """Prep notes written by Claude. Raises on API errors (see agent.explain_error)."""
    return prep_with_claude(event, profile, api_key, model)
