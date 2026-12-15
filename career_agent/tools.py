"""MCP tool layer. Thin wrappers: all real logic lives in the modules above."""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any

from . import applier, config, db, discovery, pipeline, profile_store, resume_ingest, writer
from .classifier import classify_role
from .eligibility import can_auto_submit, check_eligibility
from .matcher import score_job


def _parse(value: str) -> Any:
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return value


def register(mcp) -> None:
    # ------------------------------------------------------------ profile
    @mcp.tool()
    def profile_status() -> dict:
        """Show profile readiness: critical gaps that block applying, evidence still needing an owner, unbacked skills."""
        p = profile_store.load()
        items = p.open_items()
        return {"profile_version": p.version, "ready_for_real_submission": not items["critical_gaps"],
                "automation": p.preferences.automation, **items,
                "backed_skills": sorted(p.backed_skills())}

    @mcp.tool()
    def update_profile(path: str, value: str) -> dict:
        """Set a profile field by dotted path, e.g. path='candidate.contact.email', value='me@x.com'.
        value is JSON (numbers, true/false, lists, objects) or plain text. Use path ending in '.-' to append to a list,
        e.g. 'candidate.experience.-'. Editable roots: candidate, preferences, work_authorization, policy."""
        p = profile_store.set_path(profile_store.load(), path, _parse(value))
        p = profile_store.save(p)
        return {"ok": True, "profile_version": p.version, "critical_gaps": p.critical_gaps()}

    @mcp.tool()
    def import_resume(path: str) -> dict:
        """Read a resume (PDF/TXT/DOCX), store it as the active resume and compare with the profile.
        Nothing in the profile is overwritten; suggested updates are returned for you to confirm."""
        p, report = resume_ingest.ingest(path, profile_store.load())
        profile_store.save(p)
        return report

    # ----------------------------------------------------------- evidence
    @mcp.tool()
    def list_unverified() -> dict:
        """Skills with no personal evidence and claims whose owner is unknown. Neither is used in letters."""
        p = profile_store.load()
        return {"skills_without_evidence": p.unbacked_skills(),
                "evidence_needing_owner": [e.model_dump() for e in p.evidence if e.owner == "unknown"],
                "all_evidence_ids": [e.id for e in p.evidence]}

    @mcp.tool()
    def add_evidence(claim: str, kind: str = "project", project: str = "", owner: str = "self",
                     verification: str = "reported", url: str = "") -> dict:
        """Add a factual claim. owner: self | team | unknown. kind: project|experience|hackathon|metric|education|dsa|other."""
        p, eid = profile_store.add_evidence(profile_store.load(), claim, kind, project or None, owner, verification, url or None)
        profile_store.save(p)
        return {"evidence_id": eid}

    @mcp.tool()
    def confirm_evidence(evidence_id: str, owner: str = "", verification: str = "", claim: str = "") -> dict:
        """Set who did the work (self/team/unknown), verification (reported/verified/unconfirmed) or reword a claim."""
        p = profile_store.confirm_evidence(profile_store.load(), evidence_id, owner or None, verification or None, claim or None)
        profile_store.save(p)
        return {"ok": True, "backed_skills": sorted(p.backed_skills())}

    @mcp.tool()
    def link_evidence(skill: str, evidence_id: str, category: str = "other") -> dict:
        """Link a skill to an evidence id so it counts as backed (only owner=self evidence backs a skill)."""
        p = profile_store.link_evidence(profile_store.load(), skill, evidence_id, category)
        profile_store.save(p)
        return {"ok": True, "backed_skills": sorted(p.backed_skills()), "still_unbacked": p.unbacked_skills()}

    # ---------------------------------------------------------- discovery
    @mcp.tool()
    def search_jobs(query: str = "intern", sources: str = "remotive,greenhouse,lever,ashby", show: int = 15) -> dict:
        """Run the 12-stage discovery pipeline across configured public sources (remotive, greenhouse, lever, ashby).
        Returns structured strong_matches, review_matches, rejected_sample, and per-stage diagnostics."""
        p = profile_store.load()
        src_list = [s.strip() for s in sources.split(",") if s.strip()]
        return pipeline.run_search(profile=p, query=query, sources=src_list, show=show)

    @mcp.tool()
    def evaluate_job(job_id: str) -> dict:
        """Full role classification, eligibility, URL validity, and 100-point fit breakdown for a fetched job."""
        job, p = db.get_job(job_id), profile_store.load()
        if not job:
            return {"error": "unknown job_id; run search_jobs first"}
        rc = classify_role(job)
        d = check_eligibility(job, p, role_cls=rc)
        s = score_job(job, p, role_cls=rc, decision=d)
        return {
            "job": job.model_dump(exclude={"description"}),
            "role_classification": rc.model_dump(),
            "eligibility": d.model_dump(),
            "fit": s.model_dump(),
            "url_valid": d.url_valid,
        }

    # -------------------------------------------------------- application
    @mcp.tool()
    def prepare_application(job_id: str) -> dict:
        """Create a tailored resume and cover letter for a job and queue it for approval.
        In 'auto' mode, safe jobs are auto-approved; everything else waits for you."""
        job, p = db.get_job(job_id), profile_store.load()
        if not job:
            return {"error": "unknown job_id; run search_jobs first"}
        existing = db.find_application(job)
        if existing:
            return {"error": "duplicate: already have an application for this company/title/location",
                    "app_id": existing["id"], "status": existing["status"]}
        d = check_eligibility(job, p)
        if d.verdict == "reject":
            return {"error": "job fails eligibility rules", "reasons": d.reasons}
        s = score_job(job, p)
        resume = writer.render_resume(job, p)
        letter, source, warnings = writer.draft_cover_letter(job, p, s)
        ok, blockers = can_auto_submit(d, p, s.score, warnings, duplicate=False)
        status = "approved" if ok else "pending_approval"
        slug = "".join(ch if ch.isalnum() else "_" for ch in f"{job.company}_{job.title}")[:60]
        out = config.OUT_DIR / slug
        out.mkdir(parents=True, exist_ok=True)
        (out / "resume.md").write_text(resume, encoding="utf-8")
        (out / "cover_letter.md").write_text(letter, encoding="utf-8")
        app_id = db.create_application(job, status, d.method, warnings, s.score, str(out))
        if ok:
            db.audit(app_id, "auto_approved", "all auto-submit conditions satisfied")
        return {"app_id": app_id, "status": status, "score": s.score, "letter_source": source,
                "fact_check_warnings": warnings, "review_reasons": d.reasons,
                "auto_blockers": blockers, "folder": str(out), "cover_letter": letter}

    @mcp.tool()
    def list_queue(status: str = "pending_approval") -> list[dict]:
        """List applications by status: pending_approval, approved, needs_manual, submitted, rejected, failed."""
        return db.list_applications(status or None)

    @mcp.tool()
    def approve_application(app_id: int) -> dict:
        """You reviewed the resume and letter and approve submission."""
        app = db.get_application(app_id)
        if not app or app["status"] != "pending_approval":
            return {"error": "application not found or not pending approval"}
        db.set_status(app_id, "approved", "approved by user")
        return {"ok": True, "next": "call apply"}

    @mcp.tool()
    def reject_application(app_id: int, reason: str = "") -> dict:
        """Drop an application from the queue."""
        db.set_status(app_id, "rejected", reason)
        return {"ok": True}

    @mcp.tool()
    def apply(app_id: int, dry_run: bool = True) -> dict:
        """Submit an approved application. Email is the only automated method. dry_run=True by default;
        real sending also requires CAREER_AGENT_LIVE=1. Other jobs return a package for you to submit by hand."""
        return applier.apply(app_id, profile_store.load(), dry_run)

    @mcp.tool()
    def mark_applied(app_id: int, note: str = "") -> dict:
        """Record that you submitted a 'needs_manual' application yourself."""
        db.set_status(app_id, "submitted", note or "submitted manually")
        return {"ok": True}

    @mcp.tool()
    def report() -> dict:
        """Pipeline summary: counts by status and the most recent applications."""
        return {"counts": db.counts(), "submitted_today": db.submitted_today(),
                "recent": db.list_applications(None, 10)}
