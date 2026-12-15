"""Typed data models. Everything the agent knows about you lives in `Profile`."""
from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .vocab import norm


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


Verification = Literal["reported", "verified", "unconfirmed"]
Owner = Literal["self", "team", "unknown"]
EvidenceKind = Literal["project", "experience", "hackathon", "metric", "education", "dsa", "other"]


class Location(Strict):
    city: str
    state: str | None = None
    country: str


class Contact(Strict):
    email: str | None = None
    phone: str | None = None
    linkedin: str | None = None
    github: str | None = None
    portfolio: str | None = None


class Education(Strict):
    degree: str
    field: str
    institution: str
    start: str | None = None
    expected_graduation: str | None = None
    cgpa: float | None = None
    cgpa_scale: float = 10
    verification: Verification = "reported"

    @model_validator(mode="after")
    def _cgpa_in_range(self):
        if self.cgpa is not None and not (0 <= self.cgpa <= self.cgpa_scale):
            raise ValueError("cgpa must be between 0 and cgpa_scale")
        return self


class Experience(Strict):
    organization: str
    title: str
    start: str | None = None
    end: str | None = None
    current: bool | None = None
    responsibilities: list[str] = Field(default_factory=list)
    verification: Verification = "reported"

    def missing(self) -> list[str]:
        out = []
        if not self.start:
            out.append("start")
        if self.end is None and self.current is None:
            out.append("end")
        if not self.responsibilities:
            out.append("responsibilities")
        return out


class Candidate(Strict):
    full_name: str
    headline: str
    location: Location
    contact: Contact = Field(default_factory=Contact)
    education: list[Education]
    experience: list[Experience] = Field(default_factory=list)


class Evidence(Strict):
    """One factual claim. Letters and resumes may only use claims that are usable()."""
    id: str
    claim: str
    kind: EvidenceKind = "other"
    project: str | None = None
    owner: Owner = "unknown"
    verification: Verification = "reported"
    url: str | None = None

    def usable(self) -> bool:
        return self.owner in ("self", "team") and self.verification != "unconfirmed"

    def backs_skills(self) -> bool:
        """Only work you personally did can back a skill claim (team work cannot)."""
        return self.owner == "self" and self.verification != "unconfirmed"


class Skill(Strict):
    name: str
    category: str = "other"
    evidence_ids: list[str] = Field(default_factory=list)


class Project(Strict):
    name: str
    summary: str
    technologies: list[str] = Field(default_factory=list)
    repository_url: str | None = None
    live_url: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)


class WorkAuth(Strict):
    authorized_countries: list[str] | None = None   # None = not answered yet
    needs_sponsorship: bool | None = None


class Preferences(Strict):
    target_roles: list[str]
    employment_types: list[Literal["internship", "fresher_full_time"]]
    locations: list[str]
    remote_regions_of_interest: list[str] = Field(default_factory=list)
    min_monthly_stipend_inr: int = Field(default=10000, ge=0)
    allow_unpaid: bool = False
    availability_days: int | None = None
    internship_months_min: int = 3
    internship_months_max: int = 6
    graduation_year: int = 2028
    automation: Literal["approval", "auto"] = "approval"


class Policy(Strict):
    manual_only_domains: list[str] = Field(default_factory=lambda: [
        "linkedin.com", "naukri.com", "indeed.com", "glassdoor.com", "internshala.com",
    ])
    max_applications_per_day: int = Field(default=10, ge=0)
    auto_min_score: int = Field(default=70, ge=0, le=100)


class ResumeRef(Strict):
    path: str
    sha256: str
    imported_at: str


class Profile(Strict):
    schema_version: str = "2.0.0"
    version: int = 1
    candidate: Candidate
    skills: list[Skill] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    work_authorization: WorkAuth = Field(default_factory=WorkAuth)
    preferences: Preferences
    policy: Policy = Field(default_factory=Policy)
    resume: ResumeRef | None = None

    @model_validator(mode="after")
    def _links_exist(self):
        ids = [e.id for e in self.evidence]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate evidence ids")
        known = set(ids)
        for s in self.skills:
            for i in s.evidence_ids:
                if i not in known:
                    raise ValueError(f"skill {s.name!r} links unknown evidence {i!r}")
        for p in self.projects:
            for i in p.evidence_ids:
                if i not in known:
                    raise ValueError(f"project {p.name!r} links unknown evidence {i!r}")
        return self

    # ---- derived views -------------------------------------------------
    def evidence_by_id(self) -> dict[str, Evidence]:
        return {e.id: e for e in self.evidence}

    def usable_evidence(self) -> list[Evidence]:
        return [e for e in self.evidence if e.usable()]

    def backed_skills(self) -> set[str]:
        by_id = self.evidence_by_id()
        out = set()
        for s in self.skills:
            if any(by_id[i].backs_skills() for i in s.evidence_ids):
                out.add(norm(s.name))
        return out

    def unbacked_skills(self) -> list[str]:
        backed = self.backed_skills()
        return [s.name for s in self.skills if norm(s.name) not in backed]

    def critical_gaps(self) -> list[str]:
        """Missing facts that block any real submission."""
        gaps = []
        c = self.candidate.contact
        if not c.email:
            gaps.append("candidate.contact.email")
        if not c.phone:
            gaps.append("candidate.contact.phone")
        if not self.resume:
            gaps.append("resume")
        if self.work_authorization.authorized_countries is None:
            gaps.append("work_authorization.authorized_countries")
        for i, e in enumerate(self.candidate.experience):
            gaps.extend(f"candidate.experience.{i}.{m}" for m in e.missing())
        return gaps

    def open_items(self) -> dict:
        unknown_owner = [e.id for e in self.evidence if e.owner == "unknown"]
        return {
            "critical_gaps": self.critical_gaps(),
            "evidence_needing_owner": unknown_owner,
            "skills_without_evidence": self.unbacked_skills(),
        }


class Job(Strict):
    id: str
    source: str
    company: str
    title: str
    location: str = ""
    url: str = ""
    description: str = ""
    department: str = ""
    employment_type_hint: str = ""
    compensation_text: str = ""
    deadline: str | None = None
    remote: bool | None = None
    apply_email: str | None = None
    posted_at: str | None = None
