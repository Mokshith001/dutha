# 🕊️ Dutha

**Dutha** (Sanskrit/Telugu *dūta*, "messenger") is an AI event finder for networking.
Tell it when you're free, where you are and what you want, and it goes out and finds
real tech meetups, hackathons and career events. It then tells you **what you'll gain**
and **what each one costs**.

Built for the Merry Shipmas hackathon, 12–19 Dec 2026.

## How it works
1. You fill in your free time, interests, goals and budget.
2. A Claude agent uses web search to find upcoming events near you (Luma, Meetup,
   Eventbrite, Devpost, uni pages…).
3. Dutha checks each event against your free time and budget, ranks them, and gives
   one networking tip per event.
4. Tick the ones you like and download them straight into your calendar (.ics).
5. Press **I want to attend** and Dutha opens the registration page in a Chromium
   window and fills in your details from **My profile** (saved locally in
   `profile.json`). Claude writes short, honest answers to free-text questions.
   If the form is hidden behind a button like Luma's "Register", Dutha clicks that
   one button to open it (the browser is always logged out, so this can't complete
   a registration). Dutha never clicks submit or pay, never ticks consent boxes,
   never touches cookie banners, payment or password fields: you review and submit
   it yourself. If there's a login wall, a bot check or no form, it gives you a
   "Copy my details" box instead.

## Run it
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium   # browser used for auto-fill
cp .env.example .env        # then paste your Anthropic API key
streamlit run app.py
```
Dutha is live-only: every search is a real web search with the key in `.env`.
If the key is missing or a search fails, it shows a clear error, never made-up events.

## Deploy on Streamlit Community Cloud
Add `ANTHROPIC_API_KEY = "..."` in the app's **Secrets**. On the hosted app:
- "I want to attend" shows a **Copy my details** box instead of opening a browser
  (a browser would open on the server, not on the visitor's screen)
- profiles are kept only for the visit, never written to the server
- each visit gets `DUTHA_SEARCHES_PER_SESSION` searches (default 3), and the whole
  site `DUTHA_SEARCHES_PER_DAY` (default 30; resets if the app restarts).
  Also set a monthly spend limit in the Anthropic Console.

## Project layout
```
app.py                 entry point: sidebar navigation
find_events.py         main page (search and event cards)
pages/                 Prep me, Follow up, My plan
dutha/agent.py         Claude + web search agent, prompt, JSON parsing
dutha/schedule.py      free-time and budget checks, ranking
dutha/ics.py           calendar export
dutha/autofill.py      registration form auto-fill (Playwright + Claude)
dutha/profile.py       your registration details (profile.json)
tests/test_autofill.py offline auto-fill checks: python tests/test_autofill.py
dutha/location.py      UK postcode (full or area) -> town, district, lat/long (free postcodes.io API, no key)
tests/test_location.py postcode checks (uses postcodes.io): python tests/test_location.py
dutha/models.py        data models
dutha/demo_cache.json  backup of real, checked search results (not used by the app)
```

## Cost
Each search costs about $0.01 plus tokens; one run uses up to 10 searches
(`DUTHA_MAX_SEARCHES`) and opens up to 10 event pages to check them
(`DUTHA_MAX_FETCHES`). A typical run is about $0.10-0.15 with the default model,
`claude-haiku-5-5`, and takes 1-2 minutes.

## Ideas for the rest of the week
- Upload your calendar (.ics) so free time is filled in automatically
- "Prep me" button: a 30-second intro and 3 questions to ask at the event
- Follow-up messages for people you met
- Save picks and track which events led to real connections
