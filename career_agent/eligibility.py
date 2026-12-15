"""Hard rules & multi-stage eligibility evaluator.
Pure functions, no network, no LLM: easy to test and to trust.
"""
from __future__ import annotations
import re
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel

from .classifier import RoleClassification, classify_role
from .models import Job, Profile

SENIOR_TITLE = re.compile(
    r"\b(senior|sr\.?|staff|principal|lead|manager|director|head of|vp|vice president|architect)\b",
    re.I,
)
YEARS_REQ = re.compile(
    r"(\d{1,2})\s*(?:\+|\s*-\s*\d{1,2}|\s+to\s+\d{1,2})?\s*(?:years?|yrs?)(?:\s+of)?\s+"
    r"(?:relevant\s+|professional\s+|work\s+|industry\s+|hands-on\s+|software\s+|engineering\s+)*experience",
    re.I,
)
PREFERRED_CTX = re.compile(
    r"\b(?:preferred|nice\s+to\s+have|bonus|a\s+plus|plus:|ideally|optional|desirable|advantage|"
    r"good\s+to\s+have|brownie\s+points)\b",
    re.I,
)
INTERN_TITLE = re.compile(r"\b(intern|internship|co[- ]?op|student\s+intern|summer\s+analyst|apprentice)\b", re.I)
INTERN_DESC = re.compile(r"\b(internship|co[- ]?op|summer\s+intern|student\s+intern)\b", re.I)
ENTRY_LEVEL = re.compile(
    r"\b(fresher|freshers|new\s+grad(?:uate)?|graduate\s+(?:software|engineer|developer|program|role)|"
    r"entry[- ]level|campus|sde[- ]?(?:i|1)\b|swe[- ]?(?:i|1)\b|"
    r"associate\s+(?:software|engineer|developer)|junior|trainee)\b",
    re.I,
)
BATCH = re.compile(
    r"(?:batch|graduat\w*|pass(?:ing|ed)?[- ]?out|class of|year of graduation)[^.\n]{0,60}?"
    r"((?:20\d{2})(?:\s*(?:,|/|and|&|or|-|to)\s*20\d{2})*)",
    re.I,
)
BATCH_AFTER = re.compile(
    r"((?:20\d{2})(?:\s*(?:,|/|and|&|or|-|to)\s*20\d{2})*)\s*(?:batch|graduates?|pass(?:ing)?[- ]?outs?|grads?)\b",
    re.I,
)
AMOUNT = re.compile(r"(?:₹|inr|rs\.?)\s*(\d[\d,]*(?:\.\d+)?)\s*(k|lpa|lakhs?|cr|crores?)?", re.I)
FOREIGN_MONEY = re.compile(r"([$€£]\s*\d[\d,]*(?:\.\d+)?\s*(?:k|/\s*(?:hr|hour|mo|month|yr|year))?|\b(?:usd|eur|gbp)\s*\d[\d,]*)", re.I)
FOREIGN_MARKER = re.compile(r"[$€£]|\b(?:usd|eur|gbp)\b", re.I)
UNPAID = re.compile(r"\bunpaid\b|no stipend|without stipend|voluntary", re.I)
US_ONLY = re.compile(
    r"(?:u\.?s\.?a?\.?|united states)[- ]?(?:only|based|residents?|citizens?)|"
    r"must (?:be )?(?:located|reside|based) in the (?:us|u\.s\.|united states)|"
    r"authori[sz]ed to work in the (?:us|u\.s\.|united states)|"
    r"remote\s*[-–,]?\s*(?:us|u\.s\.|usa|united states)\s*only",
    re.I,
)
OTHER_REGION_ONLY = re.compile(
    r"\b(?:eu|europe|european union|uk|united kingdom|canada|australia|emea|latam)\s+only\b|"
    r"must (?:be )?(?:located|reside|based) in (?:the\s+)?(?:uk|europe|canada|australia|emea)",
    re.I,
)
INDIA_ELIGIBLE = re.compile(
    r"\bindia\b|\bbengaluru\b|\bbangalore\b|\bhyderabad\b|\bpune\b|\bmumbai\b|\bdelhi\b|\bnoida\b|\bgurgaon\b|"
    r"\bgurugram\b|\bchennai\b|\bapac\b|remote\s*[-–,(]\s*india|india[- ]eligible|work\s+from\s+india",
    re.I,
)
AUTH_QUESTION = re.compile(r"sponsorship|work authori[sz]ation|right to work|eligible to work", re.I)
TIMEZONE_REQ = re.compile(r"\b(?:us|pst|est|cst|mst)\s+(?:time\s*zone|hours)\s+(?:required|mandatory|overlap)\b", re.I)
BLR = ("bengaluru", "bangalore", "blr")
INDIA_LOC = ("india", "bengaluru", "bangalore", "blr", "hyderabad", "pune", "mumbai", "delhi", "noida", "gurgaon", "gurugram", "chennai")
REMOTE_WORDS = ("remote", "anywhere", "worldwide", "work from home", "wfh", "distributed", "home based")
EMAIL_BLOCK = re.compile(r"no-?reply|donotreply", re.I)

StageName = Literal["url", "role", "employment_type", "experience", "location", "work_authorization", "compensation"]


class Decision(BaseModel):
    verdict: Literal["reject", "review", "eligible"]
    reasons: list[str] = []           # combined reject + review reasons (backwards compatible)
    rejection_reasons: list[str] = []
    review_reasons: list[str] = []
    notes: list[str] = []
    stage_failed: StageName | None = None
    method: Literal["email", "manual"] = "manual"
    employment_type: str | None = None
    role_category: str = "ambiguous"
    compensation: str = "unknown"
    url_valid: bool = True


def classify_type(job: Job) -> tuple[str | None, bool]:
    """Returns (type, inferred_from_description_only)."""
    title_hint = f"{job.title} {job.employment_type_hint}".strip()
    if INTERN_TITLE.search(title_hint):
        return "internship", False
    if ENTRY_LEVEL.search(job.title):
        return "fresher_full_time", False
    if INTERN_DESC.search(job.description or ""):
        return "internship", True
    if ENTRY_LEVEL.search(job.description or ""):
        return "fresher_full_time", True
    return None, False


def _batch_years(text: str) -> set[int]:
    years: set[int] = set()
    for pat in (BATCH, BATCH_AFTER):
        for m in pat.finditer(text):
            years.update(int(y) for y in re.findall(r"20\d{2}", m.group(1)))
    return years


def _monthly_inr_amounts(text: str) -> list[float]:
    out = []
    for m in AMOUNT.finditer(text):
        unit = (m.group(2) or "").lower()
        if unit in ("lpa", "lakh", "lakhs", "cr", "crore", "crores"):
            continue
        ctx = text[max(0, m.start() - 60): m.end() + 60].lower()
        if "month" not in ctx and "stipend" not in ctx and "/mo" not in ctx:
            continue
        val = float(m.group(1).replace(",", ""))
        if unit == "k":
            val *= 1000
        if val <= 500_000:
            out.append(val)
    return out


def _annual_inr_display(text: str) -> str | None:
    for m in AMOUNT.finditer(text):
        unit = (m.group(2) or "").lower()
        if unit in ("lpa", "lakh", "lakhs", "cr", "crore", "crores"):
            return m.group(0).strip()
    return None


def _experience_check(text: str, title: str) -> tuple[list[str], list[str]]:
    """Distinguish mandatory experience requirements from preferred/nice-to-have ones."""
    reject, review = [], []
    if SENIOR_TITLE.search(title):
        reject.append("senior_role")
    for m in YEARS_REQ.finditer(text):
        years = int(m.group(1))
        if years < 2:
            continue
        # Inspect local sentence/line window for preferred/bonus wording.
        start = max(0, m.start() - 80)
        end = min(len(text), m.end() + 80)
        window = text[start:end]
        if PREFERRED_CTX.search(window):
            review.append(f"preferred_{years}+_years_experience")
        else:
            reject.append(f"requires_{years}+_years_experience")
            break
    return reject, review


def _validate_url(url: str) -> bool:
    if not url or not url.strip():
        return False
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    # Reject bare homepages without a job path/query.
    path = parsed.path.rstrip("/")
    if not path and not parsed.query:
        return False
    if path.lower() in ("/careers", "/jobs", "/about"):
        return False
    return True


def check_eligibility(
    job: Job,
    profile: Profile,
    role_cls: RoleClassification | None = None,
) -> Decision:
    prefs = profile.preferences
    reject: list[str] = []
    review: list[str] = []
    notes: list[str] = []
    stage_failed: StageName | None = None

    def fail(stage: StageName, reason: str) -> None:
        nonlocal stage_failed
        if stage_failed is None:
            stage_failed = stage
        reject.append(reason)

    text = f"{job.title}\n{job.department}\n{job.compensation_text}\n{job.description}"

    # Stage 0: URL validity
    url_valid = _validate_url(job.url)
    if not url_valid:
        review.append("invalid_or_missing_application_url")

    # Stage 4: Role classification (software / AI relevance)
    if role_cls is None:
        role_cls = classify_role(job)
    if not role_cls.relevant:
        reason = "unrelated_role:" + (role_cls.negative_signals[0] if role_cls.negative_signals else "non_engineering")
        fail("role", reason)

    # Stage 5: Employment type
    etype, inferred = classify_type(job)
    if etype is None:
        fail("employment_type", "not_explicitly_intern_or_fresher")
    elif etype not in prefs.employment_types:
        fail("employment_type", f"employment_type_not_wanted:{etype}")
    elif inferred:
        review.append("employment_type_inferred_from_description")

    # Stage 6: Experience & graduation batch
    exp_reject, exp_review = _experience_check(text, job.title)
    for r in exp_reject:
        fail("experience", r)
    review.extend(exp_review)

    years = _batch_years(text)
    if years and prefs.graduation_year not in years:
        if etype == "fresher_full_time":
            fail("experience", f"graduation_batch_mismatch:{sorted(years)}")
        elif not ({prefs.graduation_year - 1, prefs.graduation_year} & years):
            fail("experience", f"graduation_batch_mismatch:{sorted(years)}")
        else:
            review.append(f"batch_listed:{sorted(years)}")
    elif etype == "fresher_full_time" and not years:
        # Don't silently reject graduate/entry roles that simply don't print a year!
        review.append("fulltime_batch_not_specified")

    # Stage 7: Location & work authorization
    loc = (job.location or "").lower()
    desc_lower = (job.description or "").lower()
    is_remote = bool(job.remote) or any(w in loc for w in REMOTE_WORDS)
    in_blr = any(k in loc or k in job.title.lower() for k in BLR)
    in_india = any(k in loc for k in INDIA_LOC)

    if is_remote:
        if "india" in loc or INDIA_ELIGIBLE.search(desc_lower):
            notes.append("remote_india_eligible")
        elif "worldwide" in loc or "anywhere" in loc:
            review.append("remote_worldwide_verify_india_eligibility")
        else:
            review.append("remote_region_unverified")
        if TIMEZONE_REQ.search(text):
            review.append("mandatory_timezone_check")
    elif in_blr:
        notes.append("location_bengaluru")
    elif in_india:
        review.append(f"india_non_bengaluru:{job.location}")
    else:
        if loc.strip():
            fail("location", f"location_not_supported:{job.location}")
        else:
            review.append("location_unknown")

    authorized = [c.lower() for c in (profile.work_authorization.authorized_countries or [])]
    has_us_auth = any(c in ("us", "usa", "united states") for c in authorized)
    if US_ONLY.search(text):
        if profile.work_authorization.authorized_countries is None:
            review.append("work_authorization_unanswered")
        elif not has_us_auth:
            fail("work_authorization", "requires_us_work_authorization")
    elif OTHER_REGION_ONLY.search(text) and not ("india" in loc or INDIA_ELIGIBLE.search(desc_lower)):
        review.append("regional_work_authorization_check")
    elif AUTH_QUESTION.search(text):
        review.append("work_authorization_question")

    # Stage 8: Compensation
    compensation = "unknown"
    if UNPAID.search(text) and not prefs.allow_unpaid:
        compensation = "unpaid"
        fail("compensation", "unpaid")
    else:
        amounts = _monthly_inr_amounts(text)
        annual_inr = _annual_inr_display(text)
        if amounts:
            max_amt = int(max(amounts))
            compensation = f"INR {max_amt:,}/month"
            if etype == "internship" and max_amt < prefs.min_monthly_stipend_inr:
                fail("compensation", f"stipend_below_minimum:{max_amt}")
        elif annual_inr:
            compensation = annual_inr
        elif job.compensation_text.strip():
            compensation = job.compensation_text.strip()[:80]
            notes.append("disclosed_compensation_non_inr")
        elif FOREIGN_MARKER.search(text):
            m = FOREIGN_MONEY.search(text)
            if m:
                compensation = m.group(0).strip()
            notes.append("non_inr_compensation")
        elif etype == "internship":
            review.append("stipend_unknown")
        elif etype == "fresher_full_time":
            notes.append("fulltime_compensation_unknown")

    # Application method
    method: Literal["email", "manual"] = "email" if job.apply_email else "manual"
    host = urlparse(job.url).netloc.lower()
    if any(host == d or host.endswith("." + d) for d in profile.policy.manual_only_domains):
        method = "manual"
        notes.append("platform_forbids_automation:apply_by_hand")

    verdict: Literal["reject", "review", "eligible"] = "reject" if reject else ("review" if review else "eligible")
    return Decision(
        verdict=verdict,
        reasons=reject + review,
        rejection_reasons=reject,
        review_reasons=review,
        notes=notes,
        stage_failed=stage_failed,
        method=method,
        employment_type=etype,
        role_category=role_cls.category,
        compensation=compensation,
        url_valid=url_valid,
    )


def can_auto_submit(
    decision: Decision,
    profile: Profile,
    score: int,
    warnings: list[str],
    duplicate: bool,
) -> tuple[bool, list[str]]:
    """Every condition must hold. Returns (ok, blockers)."""
    blockers = []
    if profile.preferences.automation != "auto":
        blockers.append("automation_set_to_approval")
    if decision.verdict != "eligible":
        blockers.append(f"verdict_{decision.verdict}")
    if decision.method != "email":
        blockers.append("no_permitted_automated_method")
    if not decision.url_valid:
        blockers.append("invalid_application_url")
    if score < profile.policy.auto_min_score:
        blockers.append(f"score_below_{profile.policy.auto_min_score}")
    if warnings:
        blockers.append("fact_check_warnings")
    if duplicate:
        blockers.append("duplicate")
    blockers.extend(f"profile_gap:{g}" for g in profile.critical_gaps())
    return (not blockers, blockers)


def extract_apply_email(description: str) -> str | None:
    for m in re.finditer(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", description):
        if not EMAIL_BLOCK.search(m.group(0)):
            return m.group(0)
    return None
