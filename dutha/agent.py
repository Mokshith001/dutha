"""The Dutha agent: searches the web for events and explains why each one is worth going to."""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

import anthropic

from .models import Event, UserProfile
from .schedule import describe_windows

DEFAULT_MODEL = os.getenv("DUTHA_MODEL", "claude-haiku-5-5")
MAX_SEARCHES = int(os.getenv("DUTHA_MAX_SEARCHES", "10"))
MAX_FETCHES = int(os.getenv("DUTHA_MAX_FETCHES", "10"))

SYSTEM_PROMPT = """You are Dutha, a networking scout for students and early-career people.
Your job: find REAL, upcoming networking events in ANY field that match the user's
interests and goals (not only tech: business, arts, science, healthcare, law, finance,
social impact, and so on), that the user can actually attend, and explain what they
would gain from each one.

Rules:
- Use web_search to find candidates. Look at sources such as Luma (lu.ma / luma.com),
  Meetup, Eventbrite, Devpost, university and company event pages, professional bodies
  and societies, industry associations, and community newsletters relevant to the
  user's interests. Search for events on the user's free days, not just the month.
- Use web_fetch to open each candidate's own event page before you include it, and
  take the date, start/end time, venue, organiser and price from that page.
- url must be the event's OWN page (the specific Luma / Meetup / Eventbrite / organiser
  page where you can register). Never use a listing, calendar, search or "all
  webinars" index page. If a listing links to the event page, follow it and use that.
  Aggregators (allevents.in, 10times, eventbrite search results and similar) are not
  the event's own page: follow them to the original. If you cannot find the event's
  own page, leave the event out.
- Check the full date, including month and YEAR, on the event page. Only include
  events whose date falls inside the user's date range. Search snippets and listings
  often show past or next-year editions of an event: leave those out.
- Only include the event types the user asked for.
- Prefer events that fit the user's free time windows and budget, but you may include
  a strong event that is slightly outside them; the app will flag it.
- Never invent events, dates, prices or links. If a price is not stated, set
  ticket_cost_gbp to null and say so in cost_notes.
- For ticket_cost_gbp use the cheapest standard ticket on the event page, including
  booking fees (look at the ticket section and the page's structured data, e.g.
  "lowPrice"). Use 0 only when the page says the event is free.
- travel_cost_gbp is your ESTIMATE of the full ROUND TRIP from the user's city to the
  venue and back: e.g. a UK off-peak return train with a 16-25 railcard, plus any
  tube/bus. Always give a number for in-person events (an estimate is expected; you
  do not need to look fares up). Never give a single fare. Use 0 for online events
  or events in the same town.
- Be specific in what_you_gain: name the kind of people, skills or opportunities.
- Return up to 10 events, best first. Fewer is fine: do not pad the list with weak
  matches (fit_score below 50) or events you could not verify.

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
    # Basic (non-dynamic-filtering) tool versions on purpose: with the newer ones Haiku
    # spent its whole search budget inside code execution and returned nothing.
    tools = [
        {"type": "web_search_20250305", "name": "web_search", "max_uses": MAX_SEARCHES,
         "user_location": user_location},
        # Lets the agent open each event's own page to confirm its date, venue and price.
        {"type": "web_fetch_20250910", "name": "web_fetch", "max_uses": MAX_FETCHES},
    ]
    messages = [{"role": "user", "content": build_user_prompt(profile)}]

    text = ""
    for _ in range(8):  # allow continuations if the server pauses a long turn
        response = client.messages.create(
            model=model or DEFAULT_MODEL,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            tools=tools,
            messages=messages,
        )
        if on_progress:
            for block in response.content:
                if block.type == "server_tool_use":
                    args = block.input or {}
                    if block.name == "web_search":
                        on_progress(f"Searching: {args.get('query', '')}")
                    elif block.name == "web_fetch":
                        on_progress(f"Checking: {args.get('url', '')}")
        text += _extract_text(response.content)
        if response.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": response.content})
            continue
        break

    events = parse_events(text)
    kept = [e for e in events if e.start and profile.start_date <= e.start.date() <= profile.end_date]
    if on_progress and len(kept) < len(events):
        on_progress(f"Dropped {len(events) - len(kept)} event(s) with no date or a date outside your range")
    return kept


def demo_uses_real_events() -> bool:
    """True when demo mode will show cached real events rather than made-up samples."""
    return any(not e.name.startswith("[Sample]") for e in load_sample_events())


def load_sample_events() -> list[Event]:
    """Events for demo mode: real, checked results from demo_cache.json when it exists
    and still has upcoming events, otherwise the made-up sample_events.json."""
    cache = Path(__file__).with_name("demo_cache.json")
    if cache.exists():
        try:
            events = [Event.model_validate(e) for e in json.loads(cache.read_text(encoding="utf-8"))]
            now = datetime.now()
            upcoming = [e for e in events if e.start and (e.end or e.start) >= now]
            if upcoming:
                return upcoming
        except (ValueError, OSError):
            pass  # broken cache: fall back to the samples
    path = Path(__file__).with_name("sample_events.json")
    return [Event.model_validate(e) for e in json.loads(path.read_text(encoding="utf-8"))]
