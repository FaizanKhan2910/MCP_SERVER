import pytest
from career_agent import applier, db, discovery, profile_store, writer
from career_agent.eligibility import can_auto_submit, check_eligibility
from career_agent.matcher import score_job
from career_agent.models import Job
from career_agent.vocab import find_terms


def job(**kw):
    base = dict(id="t:1", source="t", company="Acme", title="Backend Developer Intern", location="Bengaluru",
                url="https://acme.com/j/1", description="Python, FastAPI and PostgreSQL. Stipend ₹20,000 per month. "
                                                         "2028 batch welcome.")
    base.update(kw)
    return Job(**base)


# ---- vocab
def test_vocab_no_false_positives():
    assert find_terms("We use JavaScript and Node.js") == {"javascript", "node.js"}
    assert "java" not in find_terms("JavaScript only")
    assert "sql" not in find_terms("PostgreSQL")


# ---- eligibility
def test_eligible_internship():
    p = profile_store.load()
    d = check_eligibility(job(), p)
    assert d.verdict == "eligible", d.reasons


@pytest.mark.parametrize("kw,reason", [
    (dict(title="Senior Backend Engineer"), "senior_role"),
    (dict(location="Pune"), "location_not_supported"),
    (dict(description="Unpaid internship. Python."), "unpaid"),
    (dict(description="Stipend ₹5,000 per month. Python."), "stipend_below_minimum"),
    (dict(title="Software Engineer", description="Python. 3+ years of experience required."), "years"),
    (dict(title="Software Engineer", description="Python backend role."), "not_explicitly_intern_or_fresher"),
])
def test_rejections(kw, reason):
    d = check_eligibility(job(**kw), profile_store.load())
    assert d.verdict == "reject"
    assert any(reason in r for r in d.reasons), d.reasons


def test_fulltime_needs_2028_batch():
    p = profile_store.load()
    d = check_eligibility(job(title="Graduate Engineer", description="Freshers, 2025 batch. Python."), p)
    assert d.verdict == "reject"
    d = check_eligibility(job(title="Graduate Engineer", description="Freshers, 2028 batch. Python."), p)
    assert d.verdict != "reject"


def test_remote_worldwide_needs_review_and_us_only_needs_auth():
    p = profile_store.load()
    d = check_eligibility(job(location="Worldwide", remote=True), p)
    assert d.verdict == "review" and "remote_region_unverified" in d.reasons
    d = check_eligibility(job(location="Remote", remote=True, description="US only. Intern. Stipend $2000/month."), p)
    assert "work_authorization_unanswered" in d.reasons


def test_platform_policy_forces_manual():
    d = check_eligibility(job(url="https://www.linkedin.com/jobs/view/1", description="Apply at hr@acme.com. Stipend ₹20,000 per month. Python."), profile_store.load())
    assert d.method == "manual"


# ---- profile gates and evidence
def test_critical_gaps_block_auto_submit():
    p = profile_store.load()
    d = check_eligibility(job(apply_email="hr@acme.com"), p)
    ok, blockers = can_auto_submit(d, p, 99, [], False)
    assert not ok and any(b.startswith("profile_gap") for b in blockers)


def test_set_path_and_validation():
    p = profile_store.load()
    p = profile_store.set_path(p, "candidate.contact.email", "a@b.com")
    assert p.candidate.contact.email == "a@b.com"
    with pytest.raises(Exception):
        profile_store.set_path(p, "candidate.education.0.cgpa", 11)
    with pytest.raises(ValueError):
        profile_store.set_path(p, "skills.0.name", "x")
    with pytest.raises(KeyError):
        profile_store.set_path(p, "candidate.contact.emial", "x")


def test_team_work_does_not_back_skill_and_owner_unlocks():
    p = profile_store.load()
    assert "yolov8" not in p.backed_skills()
    p, eid = profile_store.add_evidence(p, "Built YOLOv8 pipeline", "project", "X", "team")
    p = profile_store.link_evidence(p, "YOLOv8", eid)
    assert "yolov8" not in p.backed_skills()
    p = profile_store.confirm_evidence(p, eid, owner="self")
    assert "yolov8" in p.backed_skills()


def test_save_versions_and_snapshots(tmp_path):
    p = profile_store.load()
    p = profile_store.save(p)
    assert p.version == 2
    assert any(profile_store.config.HISTORY_DIR.iterdir())


# ---- matcher / writer
def test_score_uses_backed_skills_more():
    p = profile_store.load()
    j = job(description="Node.js, MongoDB, Kubernetes. Stipend ₹20,000 per month.")
    s = score_job(j, p)
    assert {"node.js", "mongodb"} <= set(s.matched)
    assert "kubernetes" in s.partially_matched


def test_letter_template_passes_fact_check_and_flags_invented_skill():
    p = profile_store.load()
    j = job()
    text, source, warnings = writer.draft_cover_letter(j, p)
    assert source == "template" and warnings == []
    bad = writer.fact_check("I built systems with Kubernetes and have 3 years of experience.", p, j)
    assert "unbacked_skill:kubernetes" in bad and "claims_years_of_experience" in bad
    assert any(w.startswith("unsupported_number") for w in writer.fact_check("I improved latency by 73%.", p, j))


def test_resume_excludes_unknown_owner_claims():
    r = writer.render_resume(job(), profile_store.load())
    assert "SigmaGPT" not in r and "Wanderlust" in r
    assert "Kubernetes" not in r


# ---- db and applier
def test_dedupe_and_status_flow():
    p = profile_store.load()
    j = job(apply_email="hr@acme.com")
    db.save_job(j, 80, "eligible")
    app_id = db.create_application(j, "pending_approval", "email", [], 80, str(profile_store.config.OUT_DIR))
    assert db.find_application(j) is not None
    with pytest.raises(Exception):
        db.create_application(j, "pending_approval", "email", [], 80, "x")
    assert applier.apply(app_id, p)["ok"] is False      # not approved yet
    db.set_status(app_id, "approved")
    res = applier.apply(app_id, p)                      # profile has gaps
    assert res["ok"] is False and "gaps" in res


def test_manual_method_and_live_guard(tmp_path):
    p = profile_store.load()
    j = job()
    db.save_job(j, 80, "eligible")
    app_id = db.create_application(j, "approved", "manual", [], 80, str(tmp_path))
    assert applier.apply(app_id, p)["action"] == "manual"


# ---- discovery parsers (no network)
def test_parsers():
    rem = discovery.parse_remotive({"jobs": [{"id": 1, "title": "AI Intern", "company_name": "X", "url": "u",
                                              "candidate_required_location": "Worldwide",
                                              "description": "<p>Email jobs@x.com. Python &amp; RAG</p>"}]})
    assert rem[0].apply_email == "jobs@x.com" and "Python & RAG" in rem[0].description
    gh = discovery.parse_greenhouse("acme", {"jobs": [{"id": 5, "title": "SDE Intern", "location": {"name": "Bengaluru"},
                                                       "absolute_url": "u", "content": "&lt;p&gt;Java&lt;/p&gt;"}]})
    assert gh[0].description == "Java"
    lv = discovery.parse_lever("acme", [{"id": "a", "text": "Intern", "categories": {"location": "Remote"},
                                         "hostedUrl": "u", "descriptionPlain": "Go", "workplaceType": "remote"}])
    assert lv[0].remote is True
