"""Offline checks for dutha.autofill (no API key, headless Chromium).

Run from the project root:  python tests/test_autofill.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright  # noqa: E402

from dutha.autofill import scan_and_fill  # noqa: E402
from dutha.models import Event  # noqa: E402
from dutha.profile import RegistrationProfile  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
PROFILE = RegistrationProfile(
    full_name="Asha Test Kumar", email="asha@example.com", phone="07700 900123", status="Student",
    university="Example University", course="Computer Science", year="Final year",
    linkedin_url="https://linkedin.com/in/asha-test", github_url="https://github.com/asha-test",
    bio="Final-year CS student interested in AI and meeting engineers.")
EVENT = Event(name="Test Meetup", event_type="Meetups")


def check(cond: bool, msg: str) -> None:
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        check.failed = True


check.failed = False


def main() -> int:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()

        # 1. A normal form
        page.goto((FIXTURES / "registration_form.html").as_uri())
        res = scan_and_fill(page, PROFILE, EVENT)
        val = lambda sel: page.eval_on_selector(sel, "e => e.value")
        check(res.status == "filled", f"status is filled ({res.status})")
        check(val("#fn") == "Asha", "first name filled")
        check(val("#ln") == "Test Kumar", "last name filled")
        check(val("#em") == "asha@example.com", "email filled")
        check(val("#ph") == "07700 900123", "phone filled")
        check(val("#uni") == "Example University", "university selected")
        check(page.is_checked("input[value=final]"), "final year radio checked")
        check(val("#li") == PROFILE.linkedin_url, "LinkedIn filled")
        check(val("#why") == PROFILE.bio, "free-text question answered")
        check(val("#tshirt") == "", "t-shirt size left blank")
        check(val("#card") == "", "card number NOT filled")
        check(not page.is_checked("#terms"), "terms box NOT ticked")
        check(page.evaluate("!window.__submitted && !window.__clicked"), "form NOT submitted")
        check(val("input[type=search]") == "", "site search box ignored")
        check(not page.is_checked("#ck1") and page.is_checked("#ck2"), "cookie banner untouched")
        check(not any("geolocation" in s["field"] or "Analytics" in s["field"] for s in res.skipped),
              "cookie banner not treated as a form")
        reasons = {s["field"]: s["reason"] for s in res.skipped}
        check(any("Payment" in r for r in reasons.values()), "card field reported as skipped")
        check(any("Consent" in r for r in reasons.values()), "terms box reported as skipped")
        check(res.show_copy_box and "asha@example.com" in res.copy_text, "copy box has details")
        print(f"  filled {len(res.filled)}, skipped {len(res.skipped)}")

        # 2. Scanning again does not overwrite what is already there
        res2 = scan_and_fill(page, PROFILE, EVENT)
        check(any(s["reason"] == "Already filled in" for s in res2.skipped), "rescan keeps existing values")
        check(len(res2.filled) == 0, f"rescan fills nothing new ({len(res2.filled)})")

        # 3. Login wall
        page.goto((FIXTURES / "login_wall.html").as_uri())
        res = scan_and_fill(page, PROFILE, EVENT)
        check(res.status == "login", f"login wall detected ({res.status})")
        check(page.eval_on_selector("#u", "e => e.value") == "", "login form NOT filled")
        check("asha@example.com" in res.copy_text, "copy box offered on login wall")

        # 4. Form behind a "Register" opener (like Luma)
        page.goto((FIXTURES / "no_form.html").as_uri())
        res = scan_and_fill(page, PROFILE, EVENT)
        check(page.evaluate("window.__opened === true"), "Register opener clicked to show the form")
        check(res.status == "filled" and "Clicked" in res.message, f"form behind opener filled ({res.status})")
        check(val("#n") == PROFILE.full_name and val("#e") == PROFILE.email, "name and email filled")
        check(page.evaluate("!window.__submitted && !window.__clicked"), "form's own Register NOT clicked")
        check(page.evaluate("!window.__paid"), "Pay now NOT clicked")

        # 5. Info page: a rating widget is not a registration form; Buy is never clicked
        page.goto((FIXTURES / "info_only.html").as_uri())
        res = scan_and_fill(page, PROFILE, EVENT)
        check(res.status == "no_form", f"rating widget is not a form ({res.status})")
        check(not page.is_checked("input[value='1']") and not page.is_checked("input[value='0']"),
              "rating radios untouched")
        check(page.evaluate("!window.__paid"), "Buy tickets NOT clicked")

        # 6. Sign-up wall behind "Attend" (like Meetup); header search box ignored
        page.goto((FIXTURES / "signup_wall.html").as_uri())
        res = scan_and_fill(page, PROFILE, EVENT)
        check(res.status == "login", f"sign-up wall detected ({res.status})")
        check(page.evaluate("!window.__oauth"), "Continue with Google NOT clicked")
        check(val("header input") == "", "header search box ignored")
        browser.close()

    print("\nAll checks passed." if not check.failed else "\nSome checks FAILED.")
    return 1 if check.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
