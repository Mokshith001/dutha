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

## Run it
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then paste your Anthropic API key
streamlit run app.py
```
No key yet? Turn on **Demo mode** in the sidebar to see the app with sample events.

## Project layout
```
app.py                 Streamlit UI
dutha/agent.py         Claude + web search agent, prompt, JSON parsing
dutha/schedule.py      free-time and budget checks, ranking
dutha/ics.py           calendar export
dutha/models.py        data models
dutha/sample_events.json  made-up events for demo mode
```

## Cost
Each search costs about $0.01 plus tokens; one run uses up to 6 searches
(set `DUTHA_MAX_SEARCHES`). Default model is `claude-haiku-5-5`.

## Ideas for the rest of the week
- Upload your calendar (.ics) so free time is filled in automatically
- "Prep me" button: a 30-second intro and 3 questions to ask at the event
- Follow-up messages for people you met
- Save picks and track which events led to real connections
