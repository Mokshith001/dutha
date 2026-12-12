"""The Dutha agent: searches the web for events and explains why each one is worth going to."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import anthropic

from .models import Event, UserProfile
from .schedule import describe_windows

DEFAULT_MODEL = os.getenv("DUTHA_MODEL", "claude-haiku-5-5")
MAX_SEARCHES = int(os.getenv("DUTHA_MAX_SEARCHES", "6"))

SYSTEM_PROMPT = """You are Dutha, a networking scout for students and early-career people.
Your job: find REAL, upcoming networking events in ANY field that match the user's
interests and goals (not only tech: business, arts, science, healthcare, law, finance,
social impact, and so on), that the user can actually attend, and explain what they
would gain from each one.

Rules:
- Use the web_search tool. Look at sources such as Luma (lu.ma), Meetup, Eventbrite,
  Devpost, university and company event pages, professional bodies and societies,
  industry associations, and community newsletters relevant to the user's interests.
- Only include the event types the user asked for.
- Only include events whose date falls inside the user's date range.
- Prefer events that fit the user's free time windows and budget, but you may include
  a strong event that is slightly outside them; the app will flag it.
- Never invent events, dates, prices or links. If a price is not stated, set
  ticket_cost_gbp to null and say so in cost_notes.
- Estimate travel_cost_gbp from the user's city to the venue (e.g. a UK off-peak
  return train with a railcard); use 0 for online events or events in the same town.
- Be specific in what_you_gain: name the kind of people, skills or opportunities.
- Return between 5 and 10 events.

When you have finished searching, reply with ONLY a JSON array inside <events></events>
tags. Each item must have these keys:
name, organiser, start (ISO 8601 local time, e.g. 2026-12-16T18:30:00), end,
location, event_type (one of the user's event types, e.g. "Workshops"),
format ("in-person" | "online" | "hybrid"), url, ticket_cost_gbp,
travel_cost_gbp, cost_notes, what_you_gain (list of 2-4 short strings),
who_you_will_meet, fit_score (0-100), why_it_fits, networking_tip (one sentence
the user can act on at this event).
"""


def build_user_prompt(p: UserProfile) -> str:
    return f"""Find networking events for me.

- Where I am: {p.city} (happy to travel {p.max_travel})
- Dates: {p.start_date.isoformat()} to {p.end_date.isoformat()}
- My free time: {describe_windows(p.free_windows)}
- Interests: {", ".join(p.interests) or "open to anything relevant to my goals"}
- What I want out of it: {", ".join(p.goals) or "meet people in my field"}
- Event types I want: {", ".join(p.event_types) or "any kind of networking event"}
- Max total budget per event (ticket + travel): GBP {p.max_budget_gbp:.2f}
- About me: {p.about_me or "a university student"}
"""


def _extract_text(content) -> str:
    return "".join(getattr(b, "text", "") for b in content if getattr(b, "type", "") == "text")


def parse_events(text: str) -> list[Event]:
    match = re.search(r"<events>(.*?)</events>", text, re.S)
    raw = match.group(1) if match else text
    # Fall back to the first JSON array in the text
    if not raw.strip().startswith("["):
        arr = re.search(r"\[.*\]", raw, re.S)
        if not arr:
            raise ValueError("The agent did not return a list of events.")
        raw = arr.group(0)
    data = json.loads(raw)
    events = []
    for item in data:
        try:
            events.append(Event.model_validate(item))
        except Exception:
            continue  # skip a malformed event rather than failing the whole search
    return events


def find_events(profile: UserProfile, api_key: str | None = None, model: str | None = None,
                on_progress=None) -> list[Event]:
    """Run the agent. on_progress(str) is called with short status updates."""
    client = anthropic.Anthropic(api_key=api_key or os.getenv("ANTHROPIC_API_KEY"))
    user_location = {"type": "approximate", "city": profile.city, "country": "GB",
                     "timezone": "Europe/London"}
    tools = [{
        "type": "web_search_20250305",
        "name": "web_search",
        "max_uses": MAX_SEARCHES,
        "user_location": user_location,
    }]
    messages = [{"role": "user", "content": build_user_prompt(profile)}]

    text = ""
    for _ in range(4):  # allow a few continuations if the server pauses a long turn
        response = client.messages.create(
            model=model or DEFAULT_MODEL,
            max_tokens=8000,
            system=SYSTEM_PROMPT,
            tools=tools,
            messages=messages,
        )
        if on_progress:
            for block in response.content:
                if block.type == "server_tool_use":
                    q = (block.input or {}).get("query", "")
                    on_progress(f"Searching: {q}")
        text += _extract_text(response.content)
        if response.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": response.content})
            continue
        break

    return parse_events(text)


def load_sample_events() -> list[Event]:
    path = Path(__file__).with_name("sample_events.json")
    return [Event.model_validate(e) for e in json.loads(path.read_text())]
