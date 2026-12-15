"""Configurable software / AI role classifier.
Uses title, department, and description together so non-tech internships
(HR, People Partner, Content, Sales, Marketing, Recruiting, Finance, Legal)
are rejected while genuine engineering variations are recognized.
"""
from __future__ import annotations
import re
from typing import Literal

from pydantic import BaseModel

from .models import Job

RoleCategory = Literal[
    "software_engineering",
    "backend",
    "fullstack",
    "ai_ml",
    "python_java",
    "frontend",
    "data_devops",
    "unrelated",
    "ambiguous",
]


class RoleClassification(BaseModel):
    relevant: bool
    category: RoleCategory
    matched_signals: list[str] = []
    negative_signals: list[str] = []
    confidence: Literal["high", "medium", "low"] = "medium"


# Strong positive title patterns (ordered by specificity).
_POSITIVE_TITLE_RULES: list[tuple[RoleCategory, re.Pattern[str], str]] = [
    ("ai_ml", re.compile(
        r"\b(?:ai|a\.i\.|ml|machine\s+learning|llm|large\s+language\s+model|gen(?:erative)?\s*ai|"
        r"rag|nlp|computer\s+vision|ai\s+agent|agentic|mcp|applied\s+ai|deep\s+learning)\b"
        r".{0,24}\b(?:engineer\w*|developer\w*|intern\w*|scientist\w*|researcher\w*|fellow)\b|"
        r"\b(?:engineer\w*|developer\w*|intern\w*)\b.{0,20}\b(?:ai|ml|machine\s+learning|llm|rag|nlp|gen(?:erative)?\s*ai)\b",
        re.I,
    ), "ai_ml_title"),
    ("fullstack", re.compile(
        r"\bfull[\s-]*stack\b", re.I,
    ), "fullstack_title"),
    ("backend", re.compile(
        r"\bback[\s-]*end\b|\bapi\s+engineer\w*|\bdistributed\s+systems?\b|\bserver[\s-]*side\b", re.I,
    ), "backend_title"),
    ("python_java", re.compile(
        r"\b(?:python|java|node\.?js|typescript|javascript|golang|fastapi|django|spring\s*boot)\s+"
        r"(?:developer|engineer|intern|programmer)\b", re.I,
    ), "language_dev_title"),
    ("software_engineering", re.compile(
        r"\bsoftware\s+(?:development\s+)?(?:engineer\w*|developer\w*|intern\w*)\b|"
        r"\bsde\b|\bswe\b|\bgraduate\s+software\b|\bjunior\s+software\b|"
        r"\bplatform\s+engineer\w*|\bsystems?\s+engineer\w*|\bapplication\s+developer\w*|"
        r"\bprogrammer\b|\bmember\s+of\s+technical\s+staff\b|\bmts\b", re.I,
    ), "software_eng_title"),
    ("frontend", re.compile(
        r"\bfront[\s-]*end\b|\breact(?:\.js)?\s+(?:developer|engineer)\b|\bnext\.?js\s+(?:developer|engineer)\b|"
        r"\bui\s+engineer\w*|\bweb\s+developer\w*", re.I,
    ), "frontend_title"),
    ("data_devops", re.compile(
        r"\bdata\s+engineer\w*|\bdevops\b|\bsre\b|\bsite\s+reliability\b|\bcloud\s+engineer\w*|\bmlops\b", re.I,
    ), "data_devops_title"),
]

# Non-engineering title/department patterns (checked BEFORE generic "engineer" fallbacks).
_NEGATIVE_TITLE_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:people\s+partner|people\s+ops|people\s+operations|human\s+resources|\bhr\b|"
                r"talent\s+(?:acquisition|operations|partner)|recruiter|recruiting|recruitment|sourcer)\b", re.I),
     "hr_recruiting"),
    (re.compile(r"\b(?:content\s+(?:writer|writing|intern|marketing|creator|strategist|editor)|"
                r"copywriter|technical\s+writer|social\s+media|editorial|journalist|blog)\b", re.I),
     "content_writing"),
    (re.compile(r"\b(?:sales|account\s+executive|account\s+manager|business\s+development|\bbdr\b|\bsdr\b|"
                r"revenue\s+ops|partnerships|commercial|pre[\s-]*sales|sales\s+engineer|solutions\s+consultant)\b", re.I),
     "sales_bd"),
    (re.compile(r"\b(?:marketing|growth\s+marketer|brand|demand\s+gen|seo\b|sem\b|public\s+relations|\bpr\b|events?\b|"
                r"communications|community\s+manager|developer\s+marketing|product\s+marketing)\b", re.I),
     "marketing"),
    (re.compile(r"\b(?:finance|financial|accounting|accountant|payroll|audit|tax|treasury|fp&a|billing|collections)\b", re.I),
     "finance"),
    (re.compile(r"\b(?:legal|counsel|paralegal|compliance|policy|privacy\s+counsel)\b", re.I),
     "legal"),
    (re.compile(r"\b(?:customer\s+(?:service|support|success|care|experience)|patient\s+care|"
                r"inside\s+sales|call\s+center|office\s+(?:assistant|manager)|executive\s+assistant|"
                r"receptionist|facilities|workplace|supply\s+chain|warehouse|logistics|driver|courier|retail)\b", re.I),
     "support_ops_admin"),
    (re.compile(r"\b(?:graphic\s+design\w*|brand\s+design\w*|motion\s+design\w*|illustrator|video\s+editor|"
                r"product\s+design\w*|ux\s+research\w*|ui/ux\s+design\w*)\b", re.I),
     "design_non_eng"),
    (re.compile(r"\b(?:hardware|mechanical|electrical|civil|chemical|pcb|embedded\s+firmware\s+layout|"
                r"manufacturing|industrial\s+engineer|facilities\s+engineer|field\s+service)\b", re.I),
     "non_software_eng"),
    (re.compile(r"\b(?:product\s+manager|program\s+manager|project\s+manager|scrum\s+master|business\s+analyst|"
                r"operations\s+intern|ops\s+intern|strategy\s+intern|analyst\s*-\s*finance)\b", re.I),
     "pm_business_ops"),
]

_TECH_DEPT = re.compile(
    r"\b(?:engineering|software|product\s+eng|ai|ml|machine\s+learning|research|data|platform|infrastructure|dev)\b",
    re.I,
)
_NON_TECH_DEPT = re.compile(
    r"\b(?:people|human\s+resources|\bhr\b|talent|recruit|sales|marketing|finance|legal|support|"
    r"customer\s+success|operations|content|communications|design|admin|workplace|general\s+&\s+administrative)\b",
    re.I,
)
_DESC_TECH_SIGNALS = re.compile(
    r"\b(?:python|java|javascript|typescript|react|next\.?js|node\.?js|fastapi|django|flask|express|"
    r"postgresql|mongodb|sql|rest\s+api|graphql|docker|kubernetes|git|ci/cd|llm|rag|machine\s+learning|"
    r"data\s+structures|algorithms|backend|full[\s-]*stack|unit\s+tests|github|microservices)\b",
    re.I,
)


def classify_role(job: Job) -> RoleClassification:
    """Classify whether a job is relevant to software / AI engineering."""
    title = job.title or ""
    dept = job.department or ""
    desc = job.description or ""

    neg_title = [label for pat, label in _NEGATIVE_TITLE_RULES if pat.search(title)]
    pos_hits = [(cat, label) for cat, pat, label in _POSITIVE_TITLE_RULES if pat.search(title)]

    # Strong non-tech title always rejects unless it's clearly a software/AI engineering title too.
    if neg_title:
        # e.g. "Sales Engineer", "People Partner", "Content - Intern", "Senior Internal Events Manager"
        if not pos_hits or any(l in ("hr_recruiting", "content_writing", "sales_bd", "marketing", "finance", "legal") for l in neg_title):
            return RoleClassification(
                relevant=False,
                category="unrelated",
                matched_signals=[l for _, l in pos_hits],
                negative_signals=neg_title,
                confidence="high",
            )

    if pos_hits:
        cat, _ = pos_hits[0]
        return RoleClassification(
            relevant=True,
            category=cat,
            matched_signals=[l for _, l in pos_hits],
            negative_signals=neg_title,
            confidence="high",
        )

    # Check non-tech department when title is vague (e.g. "Intern", "Associate").
    if dept and _NON_TECH_DEPT.search(dept) and not _TECH_DEPT.search(dept):
        return RoleClassification(
            relevant=False,
            category="unrelated",
            negative_signals=[f"dept:{dept}"],
            confidence="high",
        )

    # Generic engineering / tech title check — require tech department or strong tech description.
    generic_eng = re.search(r"\b(?:engineer|developer|intern|internship|trainee|graduate|apprentice)\b", title, re.I)
    if generic_eng:
        tech_matches = list({m.group(0).lower() for m in _DESC_TECH_SIGNALS.finditer(desc)})
        if (_TECH_DEPT.search(dept) if dept else False) or len(tech_matches) >= 3:
            return RoleClassification(
                relevant=True,
                category="software_engineering",
                matched_signals=["generic_eng_with_tech_signals"] + tech_matches[:5],
                confidence="medium",
            )
        if not desc.strip():
            return RoleClassification(
                relevant=True,
                category="ambiguous",
                matched_signals=["generic_title_missing_description"],
                confidence="low",
            )
        return RoleClassification(
            relevant=False,
            category="unrelated",
            negative_signals=["no_software_engineering_signals"],
            confidence="medium",
        )

    return RoleClassification(
        relevant=False,
        category="unrelated",
        negative_signals=["title_not_engineering"],
        confidence="high",
    )
