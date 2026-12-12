"""Checks for dutha.location (postcode lookup).

The parsing checks run offline; the lookups call the free postcodes.io API.
Run from the project root:  python tests/test_location.py
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dutha import location  # noqa: E402
from dutha.agent import build_user_prompt  # noqa: E402
from dutha.models import UserProfile  # noqa: E402

failed = False


def check(cond: bool, msg: str) -> None:
    global failed
    print(("PASS " if cond else "FAIL ") + msg)
    failed |= not cond


# ---------- parsing (offline) ----------
check(location.parse("AL10") == ("outward", "AL10", None), "AL10 is an outward code")
check(location.parse(" sw1a ") == ("outward", "SW1A", None), "lower case and spaces are fine")
check(location.parse("al10 9ab") == ("full", "AL10", "AL10 9AB"), "full postcode keeps only AL10")
check(location.parse("SW1A1AA") == ("full", "SW1A", "SW1A 1AA"), "full postcode without a space")
check(location.parse("M1") == ("outward", "M1", None), "one-letter area M1")
for bad in ("London", "12345", "AL10 9", "", "ZZZZ"):
    check(location.parse(bad)[0] == "invalid", f"'{bad}' is not a postcode")

# ---------- live lookups ----------
al10 = location.lookup("AL10")
check(al10.place is not None and al10.place.label == "Hatfield, Hertfordshire",
      f"AL10 -> {al10.place and al10.place.label}")
check(al10.place is not None and al10.place.district == "Welwyn Hatfield"
      and abs(al10.place.latitude - 51.76) < 0.05 and abs(al10.place.longitude + 0.23) < 0.05,
      "AL10 district and lat/long")
check(al10.trimmed_from is None, "partial code is not reported as trimmed")

sw1a = location.lookup("SW1A")
check(sw1a.place is not None and sw1a.place.label == "Westminster, London",
      f"SW1A -> {sw1a.place and sw1a.place.label}")

full = location.lookup("AL10 9AB")
check(full.place is not None and full.place.outcode == "AL10" and full.trimmed_from == "AL10 9AB",
      "full postcode is checked, then only AL10 is used")
check(full.place == al10.place, "full postcode gives the same place as its area")

for bad, why in (("ZZ99", "unknown area"), ("AL10 0ZZ", "unknown full postcode"),
                 ("London", "not a postcode")):
    res = location.lookup(bad)
    check(res.place is None and bool(res.error), f"{why}: {res.error}")

old_api = location.API
location.API = "http://127.0.0.1:9"  # nothing listens here
location.outcode_place.clear()
down = location.lookup("LS1")
location.API = old_api
check(down.place is None and "Couldn't reach" in (down.error or ""), "service down: clear message")

# ---------- what the agent gets ----------
p = al10.place
profile = UserProfile(city=p.label, postcode_area=p.outcode, town=p.town, district=p.district,
                      latitude=p.latitude, longitude=p.longitude,
                      start_date=date(2026, 12, 14), end_date=date(2026, 12, 20))
prompt = build_user_prompt(profile)
check("Hatfield, Welwyn Hatfield district" in prompt and "AL10" in prompt
      and f"latitude {p.latitude}" in prompt, "prompt has town, district, area and lat/long")

print("\nAll checks passed." if not failed else "\nSome checks FAILED.")
raise SystemExit(1 if failed else 0)
