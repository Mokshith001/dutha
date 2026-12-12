"""Follow-up messages for someone you met at an event."""
from __future__ import annotations

import json
import re
from typing import Optional

import anthropic
from pydantic import BaseModel

from .agent import DEFAULT_MODEL
from .models import Event
from .prep import short_name
from .profile import RegistrationProfile

LINKEDIN_LIMIT = 300  # LinkedIn's limit for a connection request note


class FollowUp(BaseModel):
    linkedin_message: str
    email_subject: str
    email_body: str


SYSTEM = f"""You draft follow-up messages for a student who met someone at a networking
event. Use only the facts given (the event, the person's name, the student's note about
them, and the student's profile). Never invent shared history, promises or details that
are not in the note. Write warm, natural, concise British English, no clichés.

- linkedin_message: a connection request note, UNDER {LINKEDIN_LIMIT - 20} characters
  including spaces. Mention the event and one specific thing from the note.
- email_subject: short and specific.
- email_body: 80-150 words. Greeting with their first name, a reminder of where you
  met and what you talked about, one clear, low-effort ask or next step that fits the
  note, thanks, and sign off with the student's full name. Plain text, no placeholders
  unless a fact is missing.
"""


def first_name(name: str) -> str:
    return name.strip().split()[0] if name.strip() else "there"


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
        "me": {k: v for k, v in profile.model_dump().items() if k not in ("phone",) and v},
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


def followup_template(event: Event, person: str, note: str, profile: RegistrationProfile) -> FollowUp:
    """No-API version for demo mode."""
    who = first_name(person)
    me = profile.full_name or "[your name]"
    ev = short_name(event)
    # A template can't rephrase the note, so leave a clear gap for the user to fill.
    reminder = (f" [Mention one thing you talked about. Your note: {note.strip()}]" if note.strip()
                else " [Mention one thing you talked about.]")
    linkedin = fit_linkedin(f"Hi {who}, great to meet you at {ev}! I really enjoyed our conversation "
                            "and would love to stay in touch.")
    if profile.course and profile.university:
        about_me = f" As a reminder, I'm studying {profile.course} at {profile.university}."
    elif profile.course:
        about_me = f" As a reminder, I'm studying {profile.course}."
    elif profile.university:
        about_me = f" As a reminder, I'm a student at {profile.university}."
    else:
        about_me = ""
    body = (f"Hi {who},\n\n"
            f"It was great to meet you at {ev}. I really enjoyed our conversation.{reminder}{about_me}\n\n"
            "If you have 15 minutes in the next few weeks, I'd love to hear a bit more about your work "
            "and any advice you have for someone starting out. No worries if you're busy.\n\n"
            f"Thanks again,\n{me}")
    if profile.linkedin_url:
        body += f"\n{profile.linkedin_url}"
    return FollowUp(linkedin_message=linkedin, email_subject=f"Great to meet you at {ev}", email_body=body)


def make_followup(event: Event, person: str, note: str, profile: RegistrationProfile,
                  api_key: str = "", model: Optional[str] = None) -> tuple[FollowUp, str]:
    """Returns (messages, source) where source is 'claude' or 'template'."""
    if api_key:
        return followup_with_claude(event, person, note, profile, api_key, model), "claude"
    return followup_template(event, person, note, profile), "template"
