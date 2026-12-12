"""Turn a UK postcode area into a town, district, county/region and lat/long.

Uses the free postcodes.io API (no key). A full postcode (AL10 9AB) is looked up with
/postcodes, a partial one (AL10) with /outcodes. The full postcode is never cached here:
st.cache_data is shared by every visitor, so the app keeps it in the visitor's session.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Optional

import streamlit as st

API = "https://api.postcodes.io"
OUTWARD = r"[A-Z]{1,2}[0-9][A-Z0-9]?"
FULL_RE = re.compile(rf"^({OUTWARD})([0-9][A-Z]{{2}})$")
OUTWARD_RE = re.compile(rf"^{OUTWARD}$")


class LookupUnavailable(Exception):
    """postcodes.io couldn't be reached or answered with an unexpected error."""


@dataclass
class Place:
    outcode: str
    town: str
    district: str
    area: str  # county, or region when there is no county (e.g. London)
    latitude: float
    longitude: float

    @property
    def label(self) -> str:
        return ", ".join(dict.fromkeys(x for x in (self.town, self.area or self.district) if x))


@dataclass
class Lookup:
    place: Optional[Place] = None
    full_postcode: Optional[str] = None  # normalised, e.g. "AL10 9AB", if one was typed
    error: Optional[str] = None
    retry: bool = False  # True when the service couldn't be reached (worth trying again)


def parse(text: str) -> tuple[str, Optional[str], Optional[str]]:
    """Return (kind, outward, full) where kind is 'outward', 'full' or 'invalid'."""
    code = re.sub(r"\s+", "", (text or "").upper())
    m = FULL_RE.match(code)
    if m:
        return "full", m.group(1), f"{m.group(1)} {m.group(2)}"
    if OUTWARD_RE.match(code):
        return "outward", code, None
    return "invalid", None, None


def _get(path: str, params: dict | None = None):
    """GET from postcodes.io. None means 'not found'; LookupUnavailable means try again later."""
    url = f"{API}/{path}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
    req = urllib.request.Request(url, headers={"User-Agent": "Dutha/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.load(resp).get("result")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise LookupUnavailable(f"postcodes.io answered {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise LookupUnavailable(str(exc)) from exc


def _first(value) -> str:
    if isinstance(value, list):
        value = value[0] if value else ""
    return value or ""


def _town(row: dict) -> str:
    parish = _first(row.get("parish"))
    if parish and "unparished" not in parish.lower():
        return parish
    return _first(row.get("admin_district"))


def _place(row: dict, outward: str, lat: float, lon: float) -> Place:
    return Place(
        outcode=outward,
        town=_town(row),
        district=_first(row.get("admin_district")),
        area=_first(row.get("admin_county")) or _first(row.get("region")),
        latitude=round(lat, 3),
        longitude=round(lon, 3),
    )


def full_postcode_place(full: str) -> Optional[Place]:
    """Not cached on purpose (see module docstring)."""
    row = _get(f"postcodes/{urllib.parse.quote(full)}")
    if not row or row.get("latitude") is None:
        return None
    return _place(row, row.get("outcode") or full.split()[0], row["latitude"], row["longitude"])


# Errors are not cached by st.cache_data, so a network blip is retried next time.
@st.cache_data(ttl=7 * 24 * 3600, show_spinner=False)
def outcode_place(outward: str) -> Optional[Place]:
    area = _get(f"outcodes/{urllib.parse.quote(outward)}")
    if not area or area.get("latitude") is None:
        return None
    lat, lon = area["latitude"], area["longitude"]
    # The outcode result lists every district it touches; the postcode nearest its
    # centre gives one town, district and county/region.
    near = _get("postcodes", {"lat": lat, "lon": lon, "limit": 1, "radius": 2000}) or []
    row = near[0] if near else area
    return _place(row, outward, lat, lon)


def lookup(text: str) -> Lookup:
    kind, outward, full = parse(text)
    if kind == "invalid":
        return Lookup(error=f"“{text.strip()}” doesn't look like a UK postcode.")
    try:
        place = full_postcode_place(full) if kind == "full" else outcode_place(outward)
    except LookupUnavailable:
        return Lookup(error="Couldn't reach the postcode lookup service right now.", retry=True)
    if place is None:
        what = f"the postcode {full}" if kind == "full" else f"the postcode area {outward}"
        return Lookup(error=f"Couldn't find {what}.")
    return Lookup(place=place, full_postcode=full)
