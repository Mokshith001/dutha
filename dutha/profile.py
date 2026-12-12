"""The user's registration details, saved locally in profile.json (gitignored)."""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

PROFILE_PATH = Path(__file__).resolve().parent.parent / "profile.json"


class RegistrationProfile(BaseModel):
    full_name: str = ""
    email: str = ""
    phone: str = ""
    university: str = ""
    course: str = ""
    year: str = ""
    linkedin_url: str = ""
    github_url: str = ""
    bio: str = ""

    @property
    def first_name(self) -> str:
        return self.full_name.split()[0] if self.full_name.strip() else ""

    @property
    def last_name(self) -> str:
        parts = self.full_name.split()
        return " ".join(parts[1:]) if len(parts) > 1 else ""

    def is_empty(self) -> bool:
        return not (self.full_name.strip() or self.email.strip())


def load_profile(path: Path = PROFILE_PATH) -> RegistrationProfile:
    try:
        return RegistrationProfile.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (FileNotFoundError, ValueError):
        return RegistrationProfile()


def save_profile(profile: RegistrationProfile, path: Path = PROFILE_PATH) -> None:
    path.write_text(json.dumps(profile.model_dump(), indent=2), encoding="utf-8")
