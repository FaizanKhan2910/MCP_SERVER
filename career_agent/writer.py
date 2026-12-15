"""Resume tailoring and cover letters. Only claims from the evidence registry may be used,
and every generated text is fact-checked before it can be approved."""
from __future__ import annotations
import re

from . import llm
from .matcher import Score, score_job
from .models import Evidence, Job, Profile
from .vocab import find_terms, norm


def _relevance(ev: Evidence, job_terms: set[str]) -> tuple[int, int]:
    overlap = len(find_terms(ev.claim) & job_terms)
    return (overlap, 1 if ev.owner == "self" else 0)


def top_claims(profile: Profile, job: Job, n: int = 3) -> list[Evidence]:
    terms = find_terms(f"{job.title} {job.description}")
    pool = [e for e in profile.usable_evidence() if e.kind in ("project", "experience", "hackathon", "dsa")]
    return sorted(pool, key=lambda e: _relevance(e, terms), reverse=True)[:n]


def render_resume(job: Job, profile: Profile) -> str:
    c = profile.candidate
    terms = find_terms(f"{job.title} {job.description}")
    lines = [f"# {c.full_name}", c.headline, ""]
    contact = [x for x in (c.contact.email, c.contact.phone, c.contact.linkedin, c.contact.github, c.contact.portfolio) if x]
    contact.append(f"{c.location.city}, {c.location.country}")
    lines += [" | ".join(contact), "", "## Education"]
    for e in c.education:
        cg = f", CGPA {e.cgpa}/{int(e.cgpa_scale)}" if e.cgpa is not None else ""
        lines.append(f"- {e.degree} {e.field}, {e.institution} (expected {e.expected_graduation}){cg}")
    if c.experience:
        lines += ["", "## Experience"]
        for x in c.experience:
            span = f"{x.start or '?'} – {'present' if x.current else (x.end or '?')}"
            lines.append(f"- **{x.title}**, {x.organization} ({span})")
            lines += [f"  - {r}" for r in x.responsibilities]
    ev_by_id = profile.evidence_by_id()
    projects = sorted(profile.projects, key=lambda p: -len(
        terms & find_terms(" ".join(p.technologies + [p.summary] + [ev_by_id[i].claim for i in p.evidence_ids]))))
    shown = []
    for p in projects:
        claims = [ev_by_id[i] for i in p.evidence_ids if ev_by_id[i].usable()]
        if claims:
            shown.append((p, claims))
    if shown:
        lines += ["", "## Projects"]
        for p, claims in shown:
            links = " ".join(u for u in (p.repository_url, p.live_url) if u)
            lines.append(f"- **{p.name}** {links}".rstrip())
            lines += [f"  - {cl.claim}" for cl in claims]
    backed = sorted(profile.backed_skills(), key=lambda s: (s not in terms, s))
    if backed:
        lines += ["", "## Skills (backed by projects)", ", ".join(backed)]
    ach = [e for e in profile.usable_evidence() if e.kind in ("hackathon", "dsa")]
    if ach:
        lines += ["", "## Achievements"] + [f"- {e.claim}" for e in ach]
    return "\n".join(lines) + "\n"


def fact_check(text: str, profile: Profile, job: Job) -> list[str]:
    warnings = []
    # Skills you can back, plus technologies named inside claims you have confirmed (truthfully worded).
    allowed_terms = profile.backed_skills() | find_terms(" ".join(e.claim for e in profile.usable_evidence()))
    # Terms the *employer* wrote in its own title/company are fine to echo; claims about skills are not.
    echo_ok = find_terms(f"{job.title} {job.company}")
    for t in sorted(find_terms(text) - allowed_terms - echo_ok):
        warnings.append(f"unbacked_skill:{t}")
    corpus = " ".join([e.claim for e in profile.usable_evidence()]
                      + [job.title, job.company]
                      + [f"{e.cgpa} {e.expected_graduation}" for e in profile.candidate.education]
                      + [str(profile.preferences.availability_days or ""),
                         str(profile.preferences.internship_months_min),
                         str(profile.preferences.internship_months_max)])
    for num in sorted(set(re.findall(r"\d[\d,.]*\d|\d{2,}", text))):
        if num not in corpus and num.replace(",", "") not in corpus.replace(",", ""):
            warnings.append(f"unsupported_number:{num}")
    if re.search(r"\b\d+\+?\s*years? of (?:professional )?experience", text, re.I):
        warnings.append("claims_years_of_experience")
    return warnings


def _template_letter(job: Job, profile: Profile, score: Score) -> str:
    c, p = profile.candidate, profile.preferences
    edu = c.education[0]
    claims = top_claims(profile, job, 3)
    body = " ".join(cl.claim.rstrip(".") + "." for cl in claims)
    display = {norm(x.name): x.name for x in profile.skills}
    skills = ", ".join(display.get(m, m) for m in score.matched[:5])
    para2 = f"The overlap I can back with project work is in {skills}." if skills else ""
    avail = f" I can start within {p.availability_days} days" if p.availability_days else ""
    if avail and job.title and "intern" in job.title.lower():
        avail += f" for {p.internship_months_min}–{p.internship_months_max} months"
    avail += "." if avail else ""
    return (f"Dear Hiring Team at {job.company},\n\n"
            f"I am applying for the {job.title} position. I am a {edu.degree} {edu.field} student at "
            f"{edu.institution} (expected {edu.expected_graduation[:4] if edu.expected_graduation else ''}).\n\n"
            f"{body} {para2}{avail}\n\n"
            f"Thank you for your time.\n\nSincerely,\n{c.full_name}\n")


def draft_cover_letter(job: Job, profile: Profile, score: Score | None = None) -> tuple[str, str, list[str]]:
    """Returns (text, source, warnings). LLM output that fails the fact-check is discarded."""
    score = score or score_job(job, profile)
    if llm.available():
        facts = "\n".join(f"- {e.claim}" for e in top_claims(profile, job, 4))
        system = ("You write concise, honest cover letters for an engineering student. "
                  "Use ONLY the listed facts. Do not mention any technology, number, employer or achievement "
                  "that is not in the facts. No claims of years of experience. Max 200 words.")
        prompt = (f"Company: {job.company}\nRole: {job.title}\nCandidate: {profile.candidate.full_name}, "
                  f"{profile.candidate.education[0].degree} {profile.candidate.education[0].field} student at "
                  f"{profile.candidate.education[0].institution}\nFacts:\n{facts}\n\nJob excerpt:\n{job.description[:1200]}")
        text = llm.generate(system, prompt)
        if text:
            warnings = fact_check(text, profile, job)
            if not warnings:
                return text, "llm", []
    text = _template_letter(job, profile, score)
    return text, "template", fact_check(text, profile, job)
