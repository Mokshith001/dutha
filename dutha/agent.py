"""The Dutha agent: searches the web for events and explains why each one is worth going to."""
from __future__ import annotations

import json
import os
import re

import anthropic

from .models import Event, UserProfile
from .schedule import describe_windows

DEFAULT_MODEL = os.getenv("DUTHA_MODEL", "claude-haiku-5-5")
MAX_SEARCHES = int(os.getenv("DUTHA_MAX_SEARCHES", "10"))
MAX_FETCHES = int(os.getenv("DUTHA_MAX_FETCHES", "10"))

SYSTEM_PROMPT = """You are Dutha, a networking scout for students, working professionals,
job seekers and career changers.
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
- Travel: for each in-person or hybrid event, plan the realistic public transport route
  from the user's journey start (given in the request) to the venue, and return it as
  travel_legs, in order, going there: a list of {"mode": "bus" | "train" | "tube" |
  "tram" | "coach" | "walk", "from": "...", "to": "...", "cost_min": number,
  "cost_max": number}.
  The FIRST leg must start at the journey start itself (its "from" is the journey
  start), never at a railway station: the user does not live at the station.
    * If the nearest useful station is more than about a 15-minute walk away (roughly
      1 km or more), the first leg is a local bus to that station.
    * Otherwise the first leg is a walk to the station, with cost_min and cost_max 0.
  Then the train into the city, then the tube, tram or a bus to the venue if needed.
  Name real stops and stations (e.g. "Hatfield station", "King's Cross").
  cost_min and cost_max are your ESTIMATED range for that leg's RETURN fare (there and
  back), using typical UK fares:
    * cost_min: the cheapest realistic fare for this trip (off-peak or day return, and
      a 16-25 Railcard, 1/3 off rail fares, ONLY if the user's status is Student).
    * cost_max: the standard fare if the cheap one doesn't apply (anytime/peak return,
      no railcard).
    * Guides: London buses about £3.50-£3.70 return; buses in England outside London
      up to £3 per single (up to £6 return); tube and rail by zone and time of day.
  Say in cost_notes which fares the range covers (and the railcard, if assumed). Leave
  out short walks after the first leg. An estimate is expected; you do not need to look
  fares up. travel_cost_gbp: the midpoint of the totals (the app recomputes it from the
  legs). Online events: travel_legs [] and travel_cost_gbp 0. Venue within walking
  distance of the journey start: travel_legs [] and travel_cost_gbp 0.
- Be specific in what_you_gain: name the kind of people, skills or opportunities.
- Return up to 10 events, best first. Fewer is fine: do not pad the list with weak
  matches (fit_score below 50) or events you could not verify.

When you have finished searching, reply with ONLY a JSON array inside <events></events>
tags. Each item must have these keys:
name, organiser, start (ISO 8601 local time, e.g. 2026-12-16T18:30:00), end,
location, event_type (one of the user's event types, e.g. "Workshops"),
format ("in-person" | "online" | "hybrid"), url, ticket_cost_gbp,
travel_cost_gbp, travel_legs, cost_notes, what_you_gain (list of 2-4 short strings),
who_you_will_meet, fit_score (0-100), why_it_fits, networking_tip (one sentence
the user can act on at this event).
After </events>, add <left_out>N</left_out>: the number of promising candidate events you
found but left out ONLY because you could not confirm their details (no event page of
their own, the date or year could not be checked, or the page could not be opened).
Do not count events left out for being a weak match, the wrong type or past. Use 0 if none.
If you confirmed no events at all, reply with <events>[]</events> and the left_out tag.
"""


def describe_location(p: UserProfile) -> str:
    if p.latitude is not None and p.longitude is not None:
        district = f", {p.district} district" if p.district and p.district != p.town else ""
        return (f"{p.town or p.city}{district} ({p.city}), "
                f"around latitude {p.latitude}, longitude {p.longitude}")
    return p.city


def journey_start(p: UserProfile) -> str:
    if p.latitude is not None and p.longitude is not None:
        return f"my home in {p.town or p.city}, at latitude {p.latitude}, longitude {p.longitude}"
    return p.city


def build_user_prompt(p: UserProfile) -> str:
    return f"""Find networking events for me.

- Where I am: {describe_location(p)} (happy to travel {p.max_travel})
- Journey start for travel_legs: {journey_start(p)}
- Dates: {p.start_date.isoformat()} to {p.end_date.isoformat()}
- My free time: {describe_windows(p.free_windows)}
- Interests: {", ".join(p.interests) or "open to anything relevant to my goals"}
- What I want out of it: {", ".join(p.goals) or "meet people in my field"}
- Event types I want: {", ".join(p.event_types) or "any kind of networking event"}
- Max total budget per event (ticket + travel): GBP {p.max_budget_gbp:.2f}
- I am: {p.status or "not stated"}
- My field: {p.field or "not stated"}
- About me: {p.about_me or "not stated"}
"""


def _extract_text(content) -> str:
    return "".join(getattr(b, "text", "") for b in content if getattr(b, "type", "") == "text")


def parse_events(text: str) -> list[Event]:
    return _parse(text)[0]


def _parse(text: str) -> tuple[list[Event], int]:
    """(events, number of malformed items skipped)."""
    match = re.search(r"<events>(.*?)</events>", text, re.S)
    raw = match.group(1) if match else text
    # Fall back to the first JSON array in the text
    if not raw.strip().startswith("["):
        arr = re.search(r"\[.*\]", raw, re.S)
        if not arr:
            raise ValueError("The agent did not return a list of events.")
        raw = arr.group(0)
    data = json.loads(raw)
    events, bad = [], 0
    for item in data:
        try:
            events.append(Event.model_validate(item))
        except Exception:
            bad += 1  # skip a malformed event rather than failing the whole search
    return events, bad


def _left_out_by_claude(text: str) -> int:
    m = re.search(r"<left_out>\s*(\d+)\s*</left_out>", text)
    return int(m.group(1)) if m else 0


def find_events(profile: UserProfile, api_key: str | None = None, model: str | None = None,
                on_progress=None, stats: dict | None = None) -> list[Event]:
    """Run the agent. on_progress(str) is called with short status updates.

    If given, stats["left_out"] is set to how many found events were dropped because
    their details couldn't be confirmed (by Claude, or here: malformed, no event page,
    no date or a date outside the range).
    """
    client = anthropic.Anthropic(api_key=api_key or os.getenv("ANTHROPIC_API_KEY"))
    user_location = {"type": "approximate", "city": profile.town or profile.city,
                     "country": "GB", "timezone": "Europe/London"}
    if profile.district:
        user_location["region"] = profile.district
    # Basic (non-dynamic-filtering) tool versions on purpose: with the newer ones Haiku
    # spent its whole search budget inside code execution and returned nothing.
    tools = [
        {"type": "web_search_20250305", "name": "web_search", "max_uses": MAX_SEARCHES,
         "user_location": user_location},
        # Lets the agent open each event's own page to confirm its date, venue and price.
        {"type": "web_fetch_20250910", "name": "web_fetch", "max_uses": MAX_FETCHES},
    ]
    messages = [{"role": "user", "content": build_user_prompt(profile)}]
    say = on_progress or (lambda _msg: None)
    say(f"Looking for events near {profile.city}, "
        f"{profile.start_date:%d %b} to {profile.end_date:%d %b}...")

    text = ""
    for _ in range(8):  # allow continuations if the server pauses a long turn
        # Streamed so each search shows up the moment Claude makes it, not at the end.
        with client.messages.stream(
            model=model or DEFAULT_MODEL,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            tools=tools,
            messages=messages,
        ) as stream:
            writing = False
            for event in stream:
                # As soon as Claude starts the final list, say so (it takes a while to write).
                if event.type == "text" and not writing and "<events>" in event.snapshot:
                    writing = True
                    say("Found the events. Writing up what each one offers you...")
                if event.type != "content_block_stop":
                    continue
                block = event.content_block
                if block.type == "server_tool_use":
                    args = block.input if isinstance(block.input, dict) else {}
                    if block.name == "web_search":
                        say(f"Searching: {args.get('query', '')}")
                    elif block.name == "web_fetch":
                        say(f"Checking event page: {args.get('url', '')}")
            response = stream.get_final_message()
        text += _extract_text(response.content)
        if response.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": response.content})
            continue
        break

    events, malformed = _parse(text)
    kept = [e for e in events if e.url and e.start
            and profile.start_date <= e.start.date() <= profile.end_date]
    if len(kept) < len(events):
        say(f"Dropped {len(events) - len(kept)} event(s) with no event page, no date "
            "or a date outside your range")
    if stats is not None:
        stats["left_out"] = _left_out_by_claude(text) + malformed + len(events) - len(kept)
    return kept


def explain_error(exc: Exception) -> str:
    """A clear, user-facing message for a failed search or Claude call."""
    msg = str(getattr(exc, "message", "") or exc)
    if isinstance(exc, anthropic.APIConnectionError):
        return "Couldn't reach Claude. Check your internet connection and try again."
    if isinstance(exc, anthropic.AuthenticationError):
        return "The Anthropic API key in .env was rejected. Check ANTHROPIC_API_KEY in .env."
    if "credit balance" in msg.lower() or "billing" in msg.lower():
        return "Your Anthropic account is out of credit. Add credit in the Anthropic Console and try again."
    if isinstance(exc, anthropic.RateLimitError):
        return "Too many requests right now. Wait a minute and try again."
    if isinstance(exc, anthropic.APIStatusError) and exc.status_code >= 500:
        return "Claude is having trouble right now. Try again in a minute."
    if isinstance(exc, ValueError):
        return "The search didn't return a usable list of events. Try again."
    return f"The search failed: {msg}"
