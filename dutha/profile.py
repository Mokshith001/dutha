"""The user's registration details, saved locally in profile.json (gitignored)."""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

PROFILE_PATH = Path(__file__).resolve().parent.parent / "profile.json"

STATUSES = ["Student", "Working professional", "Job seeker", "Career changer", "Other"]
STUDENT_ONLY = ("university", "course", "year")
WORK_ONLY = ("industry", "job_title", "company")


class RegistrationProfile(BaseModel):
    full_name: str = ""
    email: str = ""
    phone: str = ""
    status: str = ""  # one of STATUSES, or "" if not chosen
    # Students
    university: str = ""
    course: str = ""
    year: str = ""
    # Everyone else
    industry: str = ""  # field or industry, e.g. Finance, Healthcare, Software
    job_title: str = ""
    company: str = ""
    linkedin_url: str = ""
    github_url: str = ""
    bio: str = ""

    @property
    def is_student(self) -> bool:
        return self.status == "Student"

    @property
    def field(self) -> str:
        """Course for students, field or industry for everyone else."""
        return self.course if self.is_student else self.industry

    @property
    def organisation(self) -> str:
        return self.university if self.is_student else self.company

    def facts(self, exclude: tuple[str, ...] = ()) -> dict:
        """Filled-in details that fit the status: no stale university for a professional."""
        hidden = WORK_ONLY if self.is_student else STUDENT_ONLY
        return {k: v for k, v in self.model_dump().items()
                if v and k not in hidden and k not in exclude}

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
