"""Follow-up messages for someone you met at an event."""
from __future__ import annotations

import json
import re
from typing import Optional

import anthropic
from pydantic import BaseModel

from .agent import DEFAULT_MODEL
from .models import Event
from .profile import RegistrationProfile

LINKEDIN_LIMIT = 300  # LinkedIn's limit for a connection request note


class FollowUp(BaseModel):
    linkedin_message: str
    email_subject: str
    email_body: str


SYSTEM = f"""You draft follow-up messages for someone who met a person at a networking
event. Their profile says whether they are a student, working professional, job seeker or
career changer, and their course or field: make the ask fit that. Use only the facts
given (the event, the person's name, the user's note about them, and the user's profile). Never invent shared history, promises or details that
are not in the note. Write warm, natural, concise British English, no clichés.

- linkedin_message: a connection request note, UNDER {LINKEDIN_LIMIT - 20} characters
  including spaces. Mention the event and one specific thing from the note.
- email_subject: short and specific.
- email_body: 80-150 words. Greeting with their first name, a reminder of where you
  met and what you talked about, one clear, low-effort ask or next step that fits the
  note, thanks, and sign off with the user's full name. Plain text, no placeholders
  unless a fact is missing.
"""


def fit_linkedin(text: str, limit: int = LINKEDIN_LIMIT) -> str:
    """Make sure a LinkedIn note fits, cutting at a sentence or word boundary."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    sentences = re.findall(r".*?[.!?](?:\s|$)", cut)
    if sentences and len("".join(sentences).strip()) >= limit // 2:
        return "".join(sentences).strip()
    return cut[: cut.rfind(" ")].rstrip(",;:- ") + "…"


def followup_with_claude(event: Event, person: str, note: str, profile: RegistrationProfile,
                         api_key: str, model: Optional[str] = None) -> FollowUp:
    client = anthropic.Anthropic(api_key=api_key)
    payload = {
        "event": {"name": event.name, "organiser": event.organiser,
                  "date": event.start.date().isoformat() if event.start else None},
        "person_met": person,
        "my_note_about_them": note,
        "me": profile.facts(exclude=("phone",)),
    }
    response = client.messages.parse(
        model=model or DEFAULT_MODEL,
        max_tokens=4000,
        system=SYSTEM,
        messages=[{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
        output_format=FollowUp,
    )
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise RuntimeError("Claude did not return follow-up messages.")
    out = response.parsed_output
    out.linkedin_message = fit_linkedin(out.linkedin_message)
    return out


def make_followup(event: Event, person: str, note: str, profile: RegistrationProfile,
                  api_key: str, model: Optional[str] = None) -> FollowUp:
    """Follow-up messages written by Claude. Raises on API errors (see agent.explain_error)."""
    return followup_with_claude(event, person, note, profile, api_key, model)
