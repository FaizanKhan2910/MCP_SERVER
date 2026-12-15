"""Transparent 12-stage job discovery & filtering pipeline.

Stages:
 1. Fetch raw listings
 2. Normalize job data
 3. Remove exact duplicates
 4. Classify role relevance
 5. Check employment type
 6. Check experience requirements
 7. Check location and work authorization
 8. Check compensation
 9. Calculate candidate-job fit
10. Assign ELIGIBLE, REVIEW, or REJECT
11. Rank results
12. Return structured strong / review / rejected diagnostic views
"""
from __future__ import annotations

from typing import Any

from . import db, discovery
from .classifier import classify_role
from .eligibility import check_eligibility
from .matcher import score_job
from .models import Job, Profile


def _format_item(job: Job, decision, score) -> dict[str, Any]:
    return {
        "job_id": job.id,
        "source": job.source,
        "company": job.company,
        "title": job.title,
        "department": job.department,
        "location": job.location,
        "employment_type": decision.employment_type or "unknown",
        "compensation": decision.compensation,
        "role_category": decision.role_category,
        "decision": decision.verdict.upper(),
        "verdict": decision.verdict,
        "fit_score": score.score,
        "score": score.score,
        "confidence": score.confidence,
        "score_breakdown": score.breakdown,
        "matched_skills": score.matched,
        "missing_skills": score.missing,
        "positive_evidence": score.positive_evidence,
        "why_match": score.explanation,
        "rejection_reasons": decision.rejection_reasons,
        "review_reasons": decision.review_reasons,
        "needs_review_because": decision.review_reasons,
        "notes": decision.notes,
        "stage_failed": decision.stage_failed,
        "method": decision.method,
        "url": job.url,
        "url_valid": decision.url_valid,
        "deadline": job.deadline,
    }


def run_search(
    profile: Profile,
    query: str = "intern",
    sources: list[str] | None = None,
    show: int = 15,
    jobs_override: list[Job] | None = None,
    save_to_db: bool = True,
) -> dict[str, Any]:
    """Run the full 12-stage discovery pipeline with per-stage diagnostics."""
    if jobs_override is not None:
        raw_jobs = list(jobs_override)
        fetched_per_source: dict[str, int] = {}
        for j in raw_jobs:
            fetched_per_source[j.source] = fetched_per_source.get(j.source, 0) + 1
        source_errors: list[str] = []
    else:
        raw_jobs, source_errors, fetched_per_source = discovery.search_with_stats(
            query=query, sources=sources,
        )

    # Stage 2: Normalize (already typed Job models; ensure whitespace trimmed)
    normalized: list[Job] = [
        j.model_copy(update={
            "company": (j.company or "").strip(),
            "title": (j.title or "").strip(),
            "location": (j.location or "").strip(),
            "url": (j.url or "").strip(),
        })
        for j in raw_jobs
    ]

    # Stage 3: Remove exact duplicates
    unique_jobs, duplicates_removed = discovery.dedupe_jobs(normalized)

    stage_reject_counts = {
        "role": 0,
        "employment_type": 0,
        "experience": 0,
        "location": 0,
        "work_authorization": 0,
        "compensation": 0,
        "url": 0,
    }
    strong_matches: list[dict[str, Any]] = []
    review_matches: list[dict[str, Any]] = []
    rejected_items: list[dict[str, Any]] = []

    for job in unique_jobs:
        role_cls = classify_role(job)
        decision = check_eligibility(job, profile, role_cls=role_cls)
        score = score_job(job, profile, role_cls=role_cls, decision=decision)

        if save_to_db:
            db.save_job(job, score.score, decision.verdict)

        item = _format_item(job, decision, score)

        if decision.verdict == "reject":
            if decision.stage_failed in stage_reject_counts:
                stage_reject_counts[decision.stage_failed] += 1
            rejected_items.append(item)
        elif decision.verdict == "eligible":
            strong_matches.append(item)
        else:
            review_matches.append(item)

    # Stage 11: Rank results (higher score, verified URL first, high confidence first)
    conf_rank = {"high": 0, "medium": 1, "low": 2}
    sort_key = lambda r: (not r["url_valid"], -r["score"], conf_rank.get(r["confidence"], 2))
    strong_matches.sort(key=sort_key)
    review_matches.sort(key=sort_key)
    # Show most informative rejected tech roles first in diagnostics sample
    rejected_items.sort(key=lambda r: (r["role_category"] == "unrelated", -r["score"]))

    diagnostics = {
        "query": query,
        "total_fetched": len(raw_jobs),
        "fetched_per_source": fetched_per_source,
        "normalized": len(normalized),
        "duplicates_removed": duplicates_removed,
        "rejected_by_role": stage_reject_counts["role"],
        "rejected_by_employment_type": stage_reject_counts["employment_type"],
        "rejected_by_experience": stage_reject_counts["experience"],
        "rejected_by_location": stage_reject_counts["location"],
        "rejected_by_work_authorization": stage_reject_counts["work_authorization"],
        "rejected_by_compensation": stage_reject_counts["compensation"],
        "rejected_by_url": stage_reject_counts["url"],
        "sent_to_review": len(review_matches),
        "eligible": len(strong_matches),
        "final_recommended": min(show, len(strong_matches) + len(review_matches)),
        "source_errors": source_errors,
    }

    combined = (strong_matches + review_matches)[:show]
    return {
        "diagnostics": diagnostics,
        "strong_matches": strong_matches[:show],
        "review_matches": review_matches[:show],
        "rejected_sample": rejected_items[:10],
        # Backwards-compatible summary fields
        "fetched": len(raw_jobs),
        "rejected_by_rules": len(rejected_items),
        "results": combined,
        "source_errors": source_errors,
    }
