"""'Prep me': a short briefing to get ready for one event."""
from __future__ import annotations

import json
import re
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


SYSTEM = """You help a student get ready for a networking event. Use only the facts in
their profile and the event details: never invent experience, projects, employers or
achievements. Write in plain, natural British English.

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
    return {k: v for k, v in p.model_dump().items() if k not in ("email", "phone") and v}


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


def short_name(event: Event) -> str:
    """Event name without bracketed extras, e.g. 'ForgeHacks December 2026'."""
    return re.sub(r"\s*\([^)]*\)", "", event.name).strip() or event.name


def prep_template(event: Event, profile: RegistrationProfile) -> PrepPack:
    """No-API version for demo mode, built from the event and profile."""
    short = short_name(event)
    intro = f"Hi, I'm {profile.full_name or '[your name]'}"
    if profile.course and profile.university:
        intro += f", studying {profile.course} at {profile.university}"
    elif profile.course or profile.university:
        intro += f", studying {profile.course or 'at ' + profile.university}"
    intro += ". "
    intro += (profile.bio.rstrip(".") + ". ") if profile.bio else "I'm getting into this area and keen to learn from people doing it. "
    intro += f"I'm at {short} to meet people working in this space and hear what they're building. What brings you here?"
    questions = [
        f"What brought you to {short}, and what are you hoping to get out of it?",
        "What's a problem you're working on right now that you'd like more people to know about?",
        "If you were starting out in this field today, what would you focus on learning first?",
    ]
    who = event.who_you_will_meet or "Speakers, organisers and anyone working on things you're curious about."
    who += " Organisers are worth a quick hello: they know everyone in the room."
    research = (f"Look up {event.organiser} and any listed speakers or sponsors on the event page"
                if event.organiser else "Look up the listed speakers and sponsors on the event page")
    research += (f" ({event.url}), and pick one thing to ask them about." if event.url
                 else ", and pick one thing to ask them about.")
    return PrepPack(intro=intro, questions=questions, who_to_look_for=who, research=research)


def make_prep(event: Event, profile: RegistrationProfile, api_key: str = "",
              model: Optional[str] = None) -> tuple[PrepPack, str]:
    """Returns (pack, source) where source is 'claude' or 'template'."""
    if api_key:
        return prep_with_claude(event, profile, api_key, model), "claude"
    return prep_template(event, profile), "template"
