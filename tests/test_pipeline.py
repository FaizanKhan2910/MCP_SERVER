"""Deterministic unit & integration tests for the repaired 12-stage career-agent pipeline.
All jobs in this file are synthetic test fixtures — NOT real vacancies.
"""
from __future__ import annotations

import httpx

from career_agent import discovery, pipeline, profile_store
from career_agent.classifier import classify_role
from career_agent.eligibility import check_eligibility
from career_agent.matcher import score_job
from career_agent.models import Job


def _syn_job(**over) -> Job:
    base = dict(
        id="syn:1",
        source="greenhouse",
        company="SyntheticCo",
        title="Software Development Engineer Intern",
        location="Bengaluru, India",
        url="https://boards.greenhouse.io/syntheticco/jobs/12345",
        description="Internship using Python, FastAPI, PostgreSQL, Docker. Stipend ₹25,000 per month.",
        department="Engineering",
        employment_type_hint="Internship",
    )
    base.update(over)
    return Job(**base)


def test_relevant_sde_internship_accepted():
    p = profile_store.load()
    d = check_eligibility(_syn_job(), p)
    assert d.verdict == "eligible"
    assert d.role_category == "software_engineering"
    assert d.url_valid is True


def test_relevant_backend_internship_accepted():
    p = profile_store.load()
    j = _syn_job(
        id="syn:2",
        title="Backend Developer Intern",
        description="Build REST APIs with Node.js, Express.js, MongoDB. Stipend ₹20,000/month.",
    )
    d = check_eligibility(j, p)
    assert d.verdict == "eligible"
    assert d.role_category == "backend"


def test_ai_ml_internship_accepted():
    p = profile_store.load()
    j = _syn_job(
        id="syn:3",
        title="AI / ML Engineer Intern",
        description="Work on RAG, LangGraph, Qdrant, Python. Stipend ₹30,000 per month.",
    )
    d = check_eligibility(j, p)
    assert d.verdict == "eligible"
    assert d.role_category == "ai_ml"


def test_unrelated_hr_internship_rejected():
    p = profile_store.load()
    j = _syn_job(
        id="syn:4",
        title="Intern - People Partner",
        department="People & HR",
        description="Support recruiting, onboarding, HR operations. Stipend ₹20,000/month.",
    )
    d = check_eligibility(j, p)
    assert d.verdict == "reject"
    assert d.stage_failed == "role"
    assert any(r.startswith("unrelated_role:") for r in d.rejection_reasons)
    assert score_job(j, p, decision=d).score <= 15


def test_unrelated_content_internship_rejected():
    p = profile_store.load()
    j = _syn_job(
        id="syn:5",
        title="Content - Intern",
        department="Marketing",
        description="Write blog posts and social media copy. Stipend ₹15,000/month.",
    )
    d = check_eligibility(j, p)
    assert d.verdict == "reject"
    assert d.stage_failed == "role"


def test_unknown_stipend_sent_to_review():
    p = profile_store.load()
    j = _syn_job(
        id="syn:6",
        description="Python, FastAPI, PostgreSQL internship. Build backend services.",
    )
    d = check_eligibility(j, p)
    assert d.verdict == "review"
    assert "stipend_unknown" in d.review_reasons


def test_below_minimum_stipend_rejected():
    p = profile_store.load()
    j = _syn_job(
        id="syn:7",
        description="Backend internship with Python. Stipend ₹5,000 per month.",
    )
    d = check_eligibility(j, p)
    assert d.verdict == "reject"
    assert d.stage_failed == "compensation"
    assert any(r.startswith("stipend_below_minimum:") for r in d.rejection_reasons)


def test_relevant_graduate_role_not_silently_rejected():
    p = profile_store.load()
    j = _syn_job(
        id="syn:8",
        title="Graduate Software Engineer",
        employment_type_hint="Full-time",
        description="Work on Python, Linux, Docker, PostgreSQL systems in Bengaluru.",
    )
    d = check_eligibility(j, p)
    assert d.verdict in ("eligible", "review")
    assert d.employment_type == "fresher_full_time"
    if d.verdict == "review":
        assert "fulltime_batch_not_specified" in d.review_reasons


def test_mandatory_excessive_experience_rejected():
    p = profile_store.load()
    j = _syn_job(
        id="syn:9",
        description="Must have 4+ years of professional experience in Python. Stipend ₹25,000/month.",
    )
    d = check_eligibility(j, p)
    assert d.verdict == "reject"
    assert d.stage_failed == "experience"


def test_preferred_experience_does_not_auto_reject():
    p = profile_store.load()
    j = _syn_job(
        id="syn:10",
        description="Internship in Python and FastAPI. 2+ years experience preferred, nice to have. Stipend ₹25,000/month.",
    )
    d = check_eligibility(j, p)
    assert d.verdict != "reject"
    assert any("preferred_2+_years_experience" in r for r in d.review_reasons)


def test_india_eligible_remote_role_accepted():
    p = profile_store.load()
    j = _syn_job(
        id="syn:11",
        location="Remote - India",
        remote=True,
        description="Remote internship open to candidates in India. Python, FastAPI. Stipend ₹20,000/month.",
    )
    d = check_eligibility(j, p)
    assert d.verdict == "eligible"
    assert "remote_india_eligible" in d.notes


def test_us_only_role_rejected():
    p = profile_store.load()
    p.work_authorization.authorized_countries = ["India"]
    j = _syn_job(
        id="syn:12",
        location="Remote",
        remote=True,
        description="US only. Must be authorized to work in the US. Intern. Stipend ₹20,000/month.",
    )
    d = check_eligibility(j, p)
    assert d.verdict == "reject"
    assert "requires_us_work_authorization" in d.rejection_reasons


def test_duplicate_jobs_removed():
    j1 = _syn_job(id="greenhouse:co:1", source="greenhouse")
    j2 = _syn_job(id="lever:co:1", source="lever")  # same company, title, location
    unique, removed = discovery.dedupe_jobs([j1, j2])
    assert len(unique) == 1
    assert removed == 1


def test_missing_job_description_handled_safely():
    p = profile_store.load()
    j = _syn_job(id="syn:14", title="Software Engineer Intern", description="")
    d = check_eligibility(j, p)
    s = score_job(j, p, decision=d)
    assert d.verdict == "review"
    assert "stipend_unknown" in d.review_reasons
    assert s.confidence == "low"


def test_invalid_application_url_flagged():
    p = profile_store.load()
    j = _syn_job(id="syn:15", url="https://example.com/")
    d = check_eligibility(j, p)
    assert d.url_valid is False
    assert "invalid_or_missing_application_url" in d.review_reasons


def test_word_boundary_query_skips_internal():
    non_intern = _syn_job(
        id="syn:16",
        title="Staff Accountant",
        department="Finance",
        employment_type_hint="Full-time",
        description="Manage internal financial controls for international subsidiaries.",
    )
    assert discovery._matches_query(non_intern, "intern") is False


def test_ashby_source_errors_reported(monkeypatch):
    def fake_load():
        return {"greenhouse": [], "lever": [], "ashby": ["broken-board"]}

    class BrokenClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, **kw):
            req = httpx.Request("GET", url)
            return httpx.Response(500, request=req)

    monkeypatch.setattr(discovery, "load_companies", fake_load)
    monkeypatch.setattr(discovery.httpx, "Client", BrokenClient)
    jobs, errors, stats = discovery.search_with_stats("intern", ["ashby"])
    assert jobs == []
    assert stats["ashby"] == 0
    assert any("ashby/broken-board" in e for e in errors)


def test_lever_pagination_works():
    pages_seen = []

    class FakeClient:
        def get(self, url, params=None):
            skip = params["skip"]
            pages_seen.append(skip)
            req = httpx.Request("GET", url)
            if skip == 0:
                return httpx.Response(200, json=[{"id": str(i), "text": f"Role {i}"} for i in range(100)], request=req)
            if skip == 100:
                return httpx.Response(200, json=[{"id": "100", "text": "Role 100"}], request=req)
            return httpx.Response(200, json=[], request=req)

    rows = discovery._fetch_lever_paginated(FakeClient(), "acme", page_size=100, max_pages=5)
    assert len(rows) == 101
    assert pages_seen == [0, 100]


def test_pipeline_ranking_and_diagnostics():
    p = profile_store.load()
    high_fit = _syn_job(
        id="syn:hi",
        title="AI Engineer Intern",
        url="https://boards.greenhouse.io/syntheticco/jobs/1",
        description="Python, FastAPI, PostgreSQL, RAG, LangGraph, MCP, Docker. Stipend ₹35,000/month.",
    )
    med_fit = _syn_job(
        id="syn:med",
        title="Software Engineer Intern",
        url="https://boards.greenhouse.io/syntheticco/jobs/2",
        description="Internship in Java, Golang, Rust, and Scala. Stipend ₹20,000/month.",
    )
    hr_bad = _syn_job(
        id="syn:hr",
        title="Intern - People Partner",
        url="https://boards.greenhouse.io/syntheticco/jobs/3",
        department="HR",
        description="Recruiting and onboarding. Stipend ₹20,000/month.",
    )
    review_job = _syn_job(
        id="syn:rev",
        title="Backend Developer Intern",
        url="https://boards.greenhouse.io/syntheticco/jobs/4",
        description="Build APIs with Python and FastAPI.",
    )
    out = pipeline.run_search(
        profile=p,
        query="intern",
        jobs_override=[med_fit, hr_bad, high_fit, review_job, high_fit],
        save_to_db=False,
    )
    diag = out["diagnostics"]
    assert diag["total_fetched"] == 5
    assert diag["duplicates_removed"] == 1
    assert diag["rejected_by_role"] == 1
    assert diag["eligible"] == 2
    assert diag["sent_to_review"] == 1
    assert out["strong_matches"][0]["job_id"] == "syn:hi"
    assert out["strong_matches"][0]["score"] > out["strong_matches"][1]["score"]
    assert all(r["role_category"] != "unrelated" for r in out["strong_matches"])
    assert all(r["role_category"] != "unrelated" for r in out["review_matches"])
