"""Auto-fill event registration forms in a visible Chromium window.

Dutha only types into fields. It never clicks submit, register, pay or any other
button, never ticks consent boxes, and never touches payment or password fields.
The window stays open so the user can review everything and submit it themselves.

Playwright's sync API must be used from a single thread, so each event gets its own
worker thread that owns the browser for as long as the window is open. The Streamlit
app talks to it through two queues (commands in, results out).
"""
from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

import anthropic
from pydantic import BaseModel

from . import config
from .agent import DEFAULT_MODEL
from .models import Event
from .profile import RegistrationProfile

SENSITIVE = re.compile(r"card|cvv|cvc|expir|security code|iban|sort code|account number|"
                       r"password|passcode|billing|payment", re.I)
CONSENT = re.compile(r"agree|terms|consent|privacy|policy|subscribe|newsletter|marketing|"
                     r"code of conduct|accept|opt.?in", re.I)
CAPTCHA_URL = re.compile(r"recaptcha|hcaptcha|turnstile|challenges\.cloudflare|arkoselabs|funcaptcha", re.I)
LOGIN_URL = re.compile(r"/(login|log-in|signin|sign-in|sign_in|auth)(/|\?|$)", re.I)
# Sign-in prompts that use buttons instead of a password field (e.g. Meetup's
# "Sign up to attend this event" with Continue with Google / Apple).
LOGIN_TEXT = re.compile(r"sign up to (attend|register|rsvp|join)|(log|sign) in to (attend|register|rsvp|"
                        r"join|continue)|continue with (google|apple|facebook|github|linkedin)", re.I)
BLOCK_TITLE = re.compile(r"just a moment|attention required|access denied|verify you are human", re.I)
MAX_FIELDS = 60

# Runs inside each frame: tags every form field with data-dutha-id and describes it.
COLLECT_JS = r"""
(startN) => {
  document.querySelectorAll('[data-dutha-id]').forEach(e => e.removeAttribute('data-dutha-id'));
  let n = startN;
  const clean = t => (t || '').replace(/\s+/g, ' ').trim().slice(0, 200);
  const visible = el => {
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  const labelOf = el => {
    if (el.labels && el.labels.length) return clean([...el.labels].map(l => l.innerText).join(' '));
    const al = el.getAttribute('aria-label'); if (al) return clean(al);
    const lb = el.getAttribute('aria-labelledby');
    if (lb) return clean(lb.split(/\s+/).map(id => (document.getElementById(id) || {}).innerText || '').join(' '));
    const wrap = el.closest('label'); if (wrap) return clean(wrap.innerText);
    let p = el.parentElement;
    for (let i = 0; i < 3 && p; i++, p = p.parentElement) {
      const t = clean(p.innerText); if (t && t.length < 150) return t;
    }
    return clean(el.placeholder || el.name || el.id);
  };
  const groupLabel = el => {
    const fs = el.closest('fieldset'); const lg = fs && fs.querySelector('legend');
    if (lg) return clean(lg.innerText);
    const rg = el.closest('[role=radiogroup]');
    if (rg) return clean(rg.getAttribute('aria-label') || '');
    return clean(el.name);
  };
  const SKIP = ['hidden', 'password', 'file', 'submit', 'button', 'reset', 'image', 'search'];
  // Cookie/consent banners are not registration forms: never touch them.
  const BANNER = '[id*="onetrust" i],[class*="onetrust" i],[id*="cookie" i],[class*="cookie" i],' +
                 '[id*="consent" i],[class*="consent" i],[id*="gdpr" i],[class*="gdpr" i],[aria-label*="cookie" i]';
  const fields = [], groups = {};
  for (const el of document.querySelectorAll('input, textarea, select')) {
    const type = (el.tagName === 'INPUT' ? (el.type || 'text') : el.tagName).toLowerCase();
    if (SKIP.includes(type) || el.disabled || el.readOnly) continue;
    if (el.closest(BANNER)) continue;
    // Site navigation and search boxes (e.g. Meetup's header) are not part of a form we fill.
    if (el.closest('header, nav, [role=search], [role=navigation], [role=banner]')) continue;
    const hint = [el.placeholder, el.getAttribute('aria-label'), el.name, el.id].join(' ');
    if (/search/i.test(hint) || ['q', 'query', 'keywords'].includes(el.name)) continue;
    const choice = type === 'radio' || type === 'checkbox';
    // Custom-styled radios/checkboxes hide the input but show its label.
    const shown = visible(el) || (choice && el.labels && [...el.labels].some(visible));
    if (!shown) continue;
    const id = 'f' + (n++);
    el.setAttribute('data-dutha-id', id);
    const f = {id, type, label: labelOf(el), name: el.name || '', placeholder: el.placeholder || '',
               autocomplete: el.getAttribute('autocomplete') || '', required: !!el.required,
               current: choice ? String(el.checked) : (el.value || '')};
    if (type === 'select') f.options = [...el.options].map(o => clean(o.text)).filter(Boolean).slice(0, 80);
    if (type === 'radio') {
      const key = el.name || id;
      if (!groups[key]) {
        groups[key] = {...f, label: groupLabel(el) || f.label, options: [], option_ids: [], current: ''};
        fields.push(groups[key]);
      }
      groups[key].options.push(labelOf(el));
      if (el.checked) groups[key].current = labelOf(el);
      groups[key].option_ids.push(id);
      continue;
    }
    fields.push(f);
  }
  return {fields, n, password: !!document.querySelector('input[type=password]')};
}
"""

# Finds one button that OPENS a registration form (e.g. Luma's "Register"), marks it
# and returns its text. Skips anything inside a form, submit buttons, links that open a
# new tab, and anything about paying. This is safe because Dutha's browser always
# starts logged out, so an opener can only show a form, never complete a registration.
FIND_OPENER_JS = r"""
() => {
  const OK = /^(register|register now|rsvp|get tickets?|attend|join event|request to join|book now|book a place|reserve a spot|reserve your spot)$/i;
  const BAD = /pay|checkout|check out|buy|purchase|order|confirm|complete|submit|save my spot/i;
  for (const e of document.querySelectorAll('button, [role=button], a')) {
    const t = (e.innerText || '').replace(/\s+/g, ' ').trim();
    if (!OK.test(t) || BAD.test(t)) continue;
    const r = e.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    if (e.closest('form') || e.form) continue;  // part of a form: could submit it
    if (e.tagName === 'A' && e.target === '_blank') continue;
    e.setAttribute('data-dutha-open', '1');
    return t;
  }
  return null;
}
"""
TEXT_TYPES = {"text", "email", "tel", "url", "number", "textarea"}


# ---------- What Claude returns ----------
class FieldFill(BaseModel):
    id: str
    value: str


class FieldSkip(BaseModel):
    id: str
    reason: str


class FillPlan(BaseModel):
    fills: list[FieldFill]
    skipped: list[FieldSkip]


MAPPING_SYSTEM = """You fill in event registration forms on behalf of the user, using
ONLY the facts in their profile. The profile's status says whether they are a student,
working professional, job seeker or career changer: answer "are you a student / what is
your role / company / university" questions from it. You are given the form's fields as JSON.

Return a plan: for each field either a value in `fills` or a reason in `skipped`.
- Use the field id exactly as given.
- Text fields: the matching profile fact (split full_name into first/last name when asked).
- select and radio fields: the value must be exactly one of the field's options.
- checkbox fields: "true" or "false", only when the profile clearly answers it.
- Free-text questions (e.g. "Why do you want to attend?"): a short, honest answer of
  1-3 sentences in the first person, based only on the bio, status, course or field,
  job title and the event.
  Never invent experience, employers, achievements or facts.
- Skip anything the profile does not answer (dietary needs, t-shirt size, pronouns,
  date of birth, address, company the user does not have, etc.). Do not guess.
- Skip consent/terms/marketing checkboxes: the user must decide those.
- Never fill payment, card or password fields.
"""


@dataclass
class AutofillResult:
    status: str  # filled | no_form | login | blocked | no_browser | error
    message: str
    url: str = ""
    filled: list[dict] = field(default_factory=list)   # {"field", "value"}
    skipped: list[dict] = field(default_factory=list)  # {"field", "reason"}
    copy_text: str = ""
    captcha: bool = False

    @property
    def show_copy_box(self) -> bool:
        return self.status != "filled" or self.captcha or bool(self.skipped)


# ---------- Mapping: Claude, with a no-API fallback ----------
def _describe(f: dict) -> dict:
    keep = ("id", "type", "label", "name", "placeholder", "autocomplete", "required", "options")
    return {k: f[k] for k in keep if f.get(k) not in (None, "", [])}


def map_with_claude(fields: list[dict], profile: RegistrationProfile, event: Event,
                    api_key: str, model: Optional[str] = None) -> FillPlan:
    client = anthropic.Anthropic(api_key=api_key)
    payload = {
        "event": {"name": event.name, "organiser": event.organiser, "type": event.event_type,
                  "what_you_gain": event.what_you_gain},
        "profile": profile.facts(),
        "fields": [_describe(f) for f in fields],
    }
    response = client.messages.parse(
        model=model or DEFAULT_MODEL,
        max_tokens=8000,
        system=MAPPING_SYSTEM,
        messages=[{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
        output_format=FillPlan,
    )
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise RuntimeError("Claude did not return a fill plan.")
    return response.parsed_output


_RULES = [  # (pattern on label/name/placeholder/autocomplete, profile attribute)
    (r"e-?mail", "email"),
    (r"linkedin", "linkedin_url"),
    (r"github", "github_url"),
    (r"first.?name|given.?name|forename|fname", "first_name"),
    (r"last.?name|surname|family.?name|lname", "last_name"),
    (r"phone|mobile|tel\b|telephone", "phone"),
    (r"job.?title|\bposition\b|occupation|\brole\b", "job_title"),
    (r"universit|college|school|institution", "university"),
    (r"company|organi[sz]ation|employer|affiliation", "organisation"),
    (r"course|degree|major|subject|programme|program|field of study", "course"),
    (r"industry|sector|profession|field of work|\bfield\b", "field"),
    (r"year of study|study year|which year|graduat|\byear\b", "year"),
    (r"current status|which best describes|\bi am a\b|are you a", "status"),
    (r"\bname\b|full.?name", "full_name"),
    (r"about you|bio|tell us|why|describe|introduce|anything else", "bio"),
]


def map_with_rules(fields: list[dict], profile: RegistrationProfile) -> FillPlan:
    """Simple keyword matching, used only if the Claude call fails (and in offline tests)."""
    fills, skipped = [], []
    facts = profile.facts()  # hides student details for non-students and vice versa
    for f in fields:
        text = " ".join(str(f.get(k, "")) for k in ("label", "name", "placeholder", "autocomplete")).lower()
        value = ""
        for pattern, attr in _RULES:
            if re.search(pattern, text):
                value = (facts.get(attr, "") if attr in RegistrationProfile.model_fields
                         else getattr(profile, attr)) or ""
                if attr == "bio" and f["type"] not in ("textarea", "text"):
                    value = ""
                break
        if value and f["type"] in ("select", "radio"):
            value = next((o for o in f.get("options", []) if value.lower() in o.lower()
                          or o.lower() in value.lower()), "")
        if f["type"] == "checkbox":
            value = ""
        if value:
            fills.append(FieldFill(id=f["id"], value=value))
        else:
            skipped.append(FieldSkip(id=f["id"], reason="No matching detail in your profile"))
    return FillPlan(fills=fills, skipped=skipped)


def build_copy_text(profile: RegistrationProfile, answers: list[tuple[str, str]]) -> str:
    rows = [("Full name", profile.full_name), ("Email", profile.email), ("Phone", profile.phone),
            ("I am a", profile.status),
            ("University", profile.university if profile.is_student else ""),
            ("Course", profile.course if profile.is_student else ""),
            ("Year", profile.year if profile.is_student else ""),
            ("Field or industry", "" if profile.is_student else profile.industry),
            ("Job title", "" if profile.is_student else profile.job_title),
            ("Company", "" if profile.is_student else profile.company),
            ("LinkedIn", profile.linkedin_url), ("GitHub", profile.github_url), ("Bio", profile.bio)]
    lines = [f"{k}: {v}" for k, v in rows if v]
    for question, answer in answers:
        lines += ["", question, answer]
    return "\n".join(lines)


GENERIC_QUESTIONS = [
    {"id": "q1", "type": "textarea", "label": "Why do you want to attend this event?"},
    {"id": "q2", "type": "textarea", "label": "What do you hope to get out of it?"},
]


# ---------- Browser work (runs on the worker thread) ----------
def _collect(page) -> tuple[list[dict], dict, bool, bool]:
    """Returns (fields, id -> frame, has_password, has_captcha) across all frames."""
    fields, frames, n = [], {}, 0
    has_password = False
    has_captcha = any(CAPTCHA_URL.search(fr.url or "") for fr in page.frames)
    for frame in page.frames:
        try:
            data = frame.evaluate(COLLECT_JS, n)
        except Exception:
            continue  # cross-origin or detached frame
        n = data["n"]
        has_password = has_password or data["password"]
        for f in data["fields"]:
            frames[f["id"]] = frame
            fields.append(f)
    return fields[:MAX_FIELDS], frames, has_password, has_captcha


def _set_checked(loc, checked: bool) -> None:
    try:
        loc.set_checked(checked, timeout=3000)
    except Exception:  # custom-styled inputs that are visually hidden
        loc.evaluate("(e, c) => { e.checked = c; e.dispatchEvent(new Event('input', {bubbles: true}));"
                     " e.dispatchEvent(new Event('change', {bubbles: true})); }", checked)


def _apply(frame, f: dict, value: str) -> None:
    sel = lambda fid: frame.locator(f'[data-dutha-id="{fid}"]')
    t = f["type"]
    if t == "select":
        try:
            sel(f["id"]).select_option(label=value, timeout=5000)
        except Exception:
            sel(f["id"]).select_option(value=value, timeout=5000)
    elif t == "radio":
        opts = [o.lower() for o in f.get("options", [])]
        v = value.lower().strip()
        idx = next((i for i, o in enumerate(opts) if o == v), None)
        if idx is None:
            idx = next((i for i, o in enumerate(opts) if v in o or o in v), None)
        if idx is None:
            raise ValueError(f"'{value}' is not one of the options")
        _set_checked(sel(f["option_ids"][idx]), True)
    elif t == "checkbox":
        _set_checked(sel(f["id"]), value.strip().lower() in ("true", "yes", "1"))
    else:
        sel(f["id"]).fill(value, timeout=5000)


def copy_details(profile: RegistrationProfile, event: Event, api_key: str = "",
                 model: Optional[str] = None) -> str:
    """Profile details plus, with an API key, short answers to common registration questions."""
    answers = []
    if api_key:
        try:
            plan = map_with_claude(GENERIC_QUESTIONS, profile, event, api_key, model)
            by_id = {q["id"]: q["label"] for q in GENERIC_QUESTIONS}
            answers = [(by_id[f.id], f.value) for f in plan.fills if f.id in by_id]
        except Exception:
            pass  # the profile details alone are still useful
    return build_copy_text(profile, answers)


def browser_problem(headless: bool) -> Optional[str]:
    """Why a visible browser can't be used here, or None if it can."""
    if not headless and config.is_hosted():
        return ("Auto-fill opens a browser on the computer running Dutha, so it only works when "
                "you run Dutha on your own computer. Here, copy your details into the form instead.")
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return "Auto-fill needs Playwright, which isn't installed here. Copy your details into the form instead."
    return None


def _login_prompt(page) -> bool:
    try:
        return bool(LOGIN_TEXT.search(page.evaluate("() => document.body.innerText")))
    except Exception:
        return False


def _open_form(page) -> Optional[str]:
    """Click one 'Register'-style opener on the top page. Returns its text, or None."""
    try:
        label = page.evaluate(FIND_OPENER_JS)
        if not label:
            return None
        page.locator('[data-dutha-open="1"]').first.click(timeout=5000)
        try:
            page.wait_for_load_state("networkidle", timeout=6000)
        except Exception:
            pass
        page.wait_for_timeout(1500)  # modals animate in
        return label
    except Exception:
        return None


def scan_and_fill(page, profile: RegistrationProfile, event: Event,
                  api_key: str = "", model: Optional[str] = None,
                  allow_open: bool = True) -> AutofillResult:
    url = page.url
    title = ""
    try:
        title = page.title()
    except Exception:
        pass
    fields, frames, has_password, has_captcha = _collect(page)

    def no_fill(status: str, message: str) -> AutofillResult:
        return AutofillResult(status=status, message=message, url=url, captcha=has_captcha,
                              copy_text=copy_details(profile, event, api_key, model))

    if BLOCK_TITLE.search(title):
        return no_fill("blocked", "The site is showing a bot check. Complete it in the browser window, "
                                  "then press Scan & fill again.")
    if has_password or LOGIN_URL.search(url):
        return no_fill("login", "This page wants you to log in first. Log in in the browser window, "
                                "open the registration form, then press Scan & fill again.")

    skipped, candidates = [], []
    for f in fields:
        text = " ".join(str(f.get(k, "")) for k in ("label", "name", "autocomplete"))
        if SENSITIVE.search(text) or f.get("autocomplete", "").startswith("cc-"):
            skipped.append({"field": f["label"] or f["name"], "reason": "Payment/password field: left for you"})
        elif f["type"] == "checkbox" and CONSENT.search(text):
            skipped.append({"field": f["label"] or f["name"], "reason": "Consent box: tick it yourself if you agree"})
        elif f["type"] != "checkbox" and f.get("current"):
            skipped.append({"field": f["label"] or f["name"], "reason": "Already filled in"})
        else:
            candidates.append(f)

    if not any(f["type"] in TEXT_TYPES for f in candidates):
        # No text fields: not a registration form (yet). Try opening one once.
        opened = _open_form(page) if allow_open else None
        if opened:
            res = scan_and_fill(page, profile, event, api_key, model, allow_open=False)
            if res.status == "no_form" and _login_prompt(page):
                res.status = "login"
                res.message = (f"Clicked “{opened}”, and the site wants you to sign in first. Sign in "
                               "in the browser window, open the registration form, then press "
                               "Scan & fill again, or use Copy my details.")
            elif res.status == "no_form":
                res.message = (f"Clicked “{opened}”, but no form appeared: the site may want you to "
                               "sign in or continue in its own steps. Carry on in the browser window, "
                               "then press Scan & fill again, or use Copy my details.")
            else:
                res.message = f"Clicked “{opened}” to open the form. " + res.message
            return res
        return no_fill("no_form", "No registration form found on this page. If there's a Register or "
                                  "Get tickets button, click it in the browser window, then press "
                                  "Scan & fill again.")

    note = ""
    plan = None
    if api_key:
        try:
            plan = map_with_claude(candidates, profile, event, api_key, model)
        except Exception as exc:
            note = f" (Claude was unavailable, so simple matching was used: {exc})"
    if plan is None:
        plan = map_with_rules(candidates, profile)

    by_id = {f["id"]: f for f in candidates}
    filled, answers, handled = [], [], set()
    for fill in plan.fills:
        f = by_id.get(fill.id)
        if f is None or fill.id in handled or not fill.value.strip():
            continue
        handled.add(fill.id)
        label = f["label"] or f["name"] or f["placeholder"] or fill.id
        try:
            _apply(frames[fill.id], f, fill.value)
            filled.append({"field": label, "value": fill.value})
            if f["type"] == "textarea":
                answers.append((label, fill.value))
        except Exception as exc:
            skipped.append({"field": label, "reason": f"Could not fill: {str(exc).splitlines()[0][:120]}"})
    for s in plan.skipped:
        f = by_id.get(s.id)
        if f is not None and s.id not in handled:
            handled.add(s.id)
            skipped.append({"field": f["label"] or f["name"] or s.id, "reason": s.reason})
    for fid, f in by_id.items():
        if fid not in handled:
            skipped.append({"field": f["label"] or f["name"] or fid, "reason": "Left blank"})

    if filled:
        message = f"Filled {len(filled)} field(s)."
    else:
        message = "Nothing new to fill: your profile doesn't answer the remaining fields."
    message += (" Check everything in the browser window and submit it yourself; "
                "Dutha never submits or pays." + note)
    if has_captcha:
        message += " There's a CAPTCHA on this page: you'll need to solve it yourself."
    return AutofillResult(status="filled", message=message, url=url,
                          filled=filled, skipped=skipped, captcha=has_captcha,
                          copy_text=build_copy_text(profile, answers))


class AutofillSession:
    """One browser window for one event, owned by its own thread."""

    def __init__(self, url: str, profile: RegistrationProfile, event: Event, api_key: str = "",
                 model: Optional[str] = None, headless: bool = False):
        self.url, self.profile, self.event = url, profile, event
        self.api_key, self.model, self.headless = api_key, model, headless
        self._commands: queue.Queue[str] = queue.Queue()
        self._results: queue.Queue[AutofillResult] = queue.Queue()
        self._thread = threading.Thread(target=self._run, daemon=True, name="dutha-autofill")
        self._thread.start()

    @property
    def alive(self) -> bool:
        return self._thread.is_alive()

    def result(self, timeout: float = 180) -> AutofillResult:
        try:
            return self._results.get(timeout=timeout)
        except queue.Empty:
            return AutofillResult(status="error", message="Timed out waiting for the page.", url=self.url)

    def rescan(self, profile: Optional[RegistrationProfile] = None) -> AutofillResult:
        if profile is not None:
            self.profile = profile
        self._commands.put("scan")
        return self.result()

    def close(self) -> None:
        self._commands.put("close")

    def _run(self) -> None:
        try:
            from playwright.sync_api import sync_playwright  # inside try: a failure must still report

            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=self.headless)
                context = browser.new_context(no_viewport=not self.headless)
                page = context.new_page()
                try:
                    page.goto(self.url, wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_load_state("networkidle", timeout=8000)
                except Exception:
                    pass  # slow pages: scan whatever has loaded
                self._results.put(scan_and_fill(page, self.profile, self.event, self.api_key, self.model))

                while browser.is_connected():
                    pages = [p for p in context.pages if not p.is_closed()]
                    if not pages:
                        break
                    try:
                        cmd = self._commands.get_nowait()
                    except queue.Empty:
                        cmd = None
                    if cmd == "close":
                        break
                    if cmd == "scan":  # newest tab: checkout often opens in a new one
                        self._results.put(scan_and_fill(pages[-1], self.profile, self.event,
                                                        self.api_key, self.model))
                        continue
                    try:
                        pages[-1].wait_for_timeout(400)  # lets Playwright process window events
                    except Exception:
                        time.sleep(0.4)
                if browser.is_connected():
                    browser.close()
        except Exception as exc:  # e.g. Chromium not installed: fall back to the copy box
            first_line = str(exc).strip().splitlines()[0][:160] if str(exc).strip() else type(exc).__name__
            self._results.put(AutofillResult(
                status="no_browser", url=self.url,
                message=f"Couldn't open a browser for auto-fill ({first_line}). "
                        "Copy your details into the form instead.",
                copy_text=copy_details(self.profile, self.event, self.api_key, self.model)))


_sessions: dict[str, AutofillSession] = {}
_lock = threading.Lock()


def attend(event: Event, profile: RegistrationProfile, api_key: str = "",
           model: Optional[str] = None, headless: Optional[bool] = None) -> AutofillResult:
    """Open (or re-scan) the event's registration page and fill what we can."""
    if headless is None:  # DUTHA_HEADLESS=1 hides the window (used by tests)
        headless = os.getenv("DUTHA_HEADLESS") == "1"
    if not event.url:
        return AutofillResult(status="error", message="This event has no link.",
                              copy_text=build_copy_text(profile, []))
    problem = browser_problem(headless)
    if problem:
        return AutofillResult(status="no_browser", message=problem, url=event.url,
                              copy_text=copy_details(profile, event, api_key, model))
    with _lock:
        session = _sessions.get(event.url)
        reuse = session is not None and session.alive
        if not reuse:
            session = AutofillSession(event.url, profile, event, api_key, model, headless)
            _sessions[event.url] = session
    return session.rescan(profile) if reuse else session.result()


def window_open(event: Event) -> bool:
    s = _sessions.get(event.url or "")
    return s is not None and s.alive
