"""Transparent 100-point evidence-weighted fit scorer.
Measures alignment with your backed skills, projects, role relevance, and preferences.
NOT a prediction or probability of selection.

Weights (total = 100):
- Technical skill alignment: 30
- Project & experience alignment: 25
- Role relevance: 20
- Internship / fresher eligibility: 10
- Location compatibility: 10
- Compensation compatibility: 5
"""
from __future__ import annotations

from pydantic import BaseModel

from .classifier import RoleClassification, classify_role
from .eligibility import Decision
from .models import Job, Profile
from .vocab import find_terms, norm


class Score(BaseModel):
    score: int
    breakdown: dict[str, int] = {}
    matched: list[str] = []
    partially_matched: list[str] = []   # listed in profile without self evidence
    missing: list[str] = []
    positive_evidence: list[str] = []
    confidence: str = "medium"          # high | medium | low
    explanation: str = ""
    note: str = "Fit score only. Not a prediction or probability of selection."


def _project_alignment(terms: set[str], profile: Profile) -> tuple[int, list[str]]:
    """Score overlap against usable project/experience evidence (0..25)."""
    if not terms:
        return 10, []
    hits: list[str] = []
    matched_terms: set[str] = set()
    for ev in profile.usable_evidence():
        ev_terms = find_terms(f"{ev.project or ''} {ev.claim}")
        overlap = terms & ev_terms
        if overlap:
            matched_terms |= overlap
            label = ev.project or ev.id
            hits.append(f"{label} ({', '.join(sorted(overlap)[:4])})")
    if not hits:
        return 5, []
    ratio = len(matched_terms) / max(1, min(len(terms), 6))
    return round(min(1.0, ratio) * 25), hits[:4]


def score_job(
    job: Job,
    profile: Profile,
    role_cls: RoleClassification | None = None,
    decision: Decision | None = None,
) -> Score:
    if role_cls is None:
        role_cls = classify_role(job)

    terms = find_terms(f"{job.title}\n{job.description}")
    backed = profile.backed_skills()
    listed = {norm(s.name) for s in profile.skills}
    matched = sorted(t for t in terms if t in backed)
    partial = sorted(t for t in terms if t in listed and t not in backed)
    missing = sorted(t for t in terms if t not in listed)

    # 1. Technical skill alignment (0..30)
    if terms:
        coverage = (len(matched) + 0.4 * len(partial)) / len(terms)
        skill_pts = round(30 * coverage)
        confidence = "high" if len(terms) >= 5 else "medium"
    else:
        skill_pts = 10 if role_cls.relevant else 0
        confidence = "low"

    # 2. Project & experience alignment (0..25)
    proj_pts, pos_evidence = _project_alignment(terms, profile) if role_cls.relevant else (0, [])

    # 3. Role relevance (0..20)
    if not role_cls.relevant:
        role_pts = 0
    elif role_cls.category in ("ai_ml", "backend", "fullstack", "python_java", "software_engineering"):
        role_pts = 20 if role_cls.confidence == "high" else 14
    elif role_cls.category in ("frontend", "data_devops"):
        role_pts = 15
    else:
        role_pts = 8

    # 4. Internship / fresher eligibility (0..10)
    etype = decision.employment_type if decision else None
    if etype in ("internship", "fresher_full_time"):
        if decision and decision.stage_failed in ("employment_type", "experience"):
            elig_pts = 2
        else:
            elig_pts = 10 if etype == "internship" else 8
    else:
        elig_pts = 0

    # 5. Location compatibility (0..10)
    loc_pts = 5
    if decision:
        if decision.stage_failed in ("location", "work_authorization"):
            loc_pts = 0
        elif "location_bengaluru" in decision.notes or "remote_india_eligible" in decision.notes:
            loc_pts = 10
        elif any("remote" in r or "india_non_bengaluru" in r for r in decision.review_reasons):
            loc_pts = 6

    # 6. Compensation compatibility (0..5)
    comp_pts = 3
    if decision:
        if decision.stage_failed == "compensation":
            comp_pts = 0
        elif decision.compensation.startswith("INR ") and "month" in decision.compensation:
            comp_pts = 5
        elif decision.compensation == "unknown":
            comp_pts = 3

    total = max(0, min(100, skill_pts + proj_pts + role_pts + elig_pts + loc_pts + comp_pts))
    # Never let an unrelated role score high.
    if not role_cls.relevant:
        total = min(total, 15)

    parts = []
    if role_cls.relevant:
        parts.append(f"role={role_cls.category}")
    else:
        parts.append("role=unrelated")
    if matched:
        parts.append(f"skills={len(matched)}/{len(terms)}")
    if pos_evidence:
        parts.append(f"evidence={len(pos_evidence)} project(s)")
    if decision:
        parts.append(f"verdict={decision.verdict}")

    return Score(
        score=total,
        breakdown={
            "skill_alignment": skill_pts,
            "project_alignment": proj_pts,
            "role_relevance": role_pts,
            "eligibility": elig_pts,
            "location": loc_pts,
            "compensation": comp_pts,
        },
        matched=matched,
        partially_matched=partial,
        missing=missing,
        positive_evidence=pos_evidence,
        confidence=confidence,
        explanation="; ".join(parts),
    )
