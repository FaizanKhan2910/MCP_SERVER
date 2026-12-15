"""Job discovery from sources that publish jobs through public APIs.
Parsers are separate from fetchers so they can be tested without a network.
"""
from __future__ import annotations
import html
import json
import re

import httpx

from . import config
from .eligibility import extract_apply_email
from .models import Job

HEADERS = {"User-Agent": "career-agent/0.2 (personal job search)"}


def _clean(raw: str | None) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _dedupe_slugs(slugs: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for s in slugs:
        key = (s or "").strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(s.strip())
    return out


def dedupe_jobs(jobs: list[Job]) -> tuple[list[Job], int]:
    """Remove exact duplicates by normalized (company, title, location) or exact non-empty URL."""
    seen_keys: set[tuple[str, str, str]] = set()
    seen_urls: set[str] = set()
    out: list[Job] = []
    removed = 0
    for j in jobs:
        key = (
            re.sub(r"\s+", " ", (j.company or "").strip().lower()),
            re.sub(r"\s+", " ", (j.title or "").strip().lower()),
            re.sub(r"\s+", " ", (j.location or "").strip().lower()),
        )
        url_key = (j.url or "").strip().lower().rstrip("/")
        if key in seen_keys or (url_key and url_key in seen_urls):
            removed += 1
            continue
        seen_keys.add(key)
        if url_key:
            seen_urls.add(url_key)
        out.append(j)
    return out, removed


def parse_remotive(payload: dict) -> list[Job]:
    jobs = []
    for j in payload.get("jobs", []):
        desc = _clean(j.get("description"))
        jobs.append(Job(
            id=f"remotive:{j['id']}",
            source="remotive",
            company=j.get("company_name", ""),
            title=j.get("title", ""),
            location=j.get("candidate_required_location", "") or "Remote",
            url=j.get("url", ""),
            description=desc,
            department=j.get("category", "") or "",
            employment_type_hint=j.get("job_type", "") or "",
            compensation_text=j.get("salary", "") or "",
            remote=True,
            apply_email=extract_apply_email(desc),
            posted_at=j.get("publication_date"),
        ))
    return jobs


def parse_greenhouse(board: str, payload: dict) -> list[Job]:
    jobs = []
    for j in payload.get("jobs", []):
        desc = _clean(j.get("content"))
        loc = (j.get("location") or {}).get("name", "")
        depts = ", ".join(d.get("name", "") for d in (j.get("departments") or []) if d.get("name"))
        jobs.append(Job(
            id=f"greenhouse:{board}:{j['id']}",
            source="greenhouse",
            company=board,
            title=j.get("title", ""),
            location=loc,
            url=j.get("absolute_url", ""),
            description=desc,
            department=depts,
            remote=True if "remote" in loc.lower() else None,
            apply_email=extract_apply_email(desc),
            posted_at=j.get("updated_at"),
        ))
    return jobs


def parse_lever(company: str, payload: list) -> list[Job]:
    jobs = []
    for j in payload:
        cats = j.get("categories") or {}
        desc = j.get("descriptionPlain") or _clean(j.get("description"))
        for lst in j.get("lists") or []:
            desc += " " + _clean(lst.get("text", "")) + " " + _clean(lst.get("content", ""))
        salary_range = j.get("salaryRange") or {}
        comp_text = ""
        if salary_range.get("min") is not None or salary_range.get("max") is not None:
            cur = salary_range.get("currency", "")
            interval = salary_range.get("interval", "")
            comp_text = f"{cur} {salary_range.get('min', '')}-{salary_range.get('max', '')} {interval}".strip()
        dept = cats.get("department") or cats.get("team") or ""
        jobs.append(Job(
            id=f"lever:{company}:{j['id']}",
            source="lever",
            company=company,
            title=j.get("text", ""),
            location=cats.get("location", "") or "",
            url=j.get("hostedUrl", ""),
            description=desc.strip(),
            department=dept,
            employment_type_hint=cats.get("commitment", "") or "",
            compensation_text=comp_text,
            remote=True if j.get("workplaceType") == "remote" else None,
            apply_email=extract_apply_email(desc),
        ))
    return jobs


def parse_ashby(company: str, payload: dict) -> list[Job]:
    jobs = []
    for j in payload.get("jobs", []):
        desc = j.get("descriptionPlain") or _clean(j.get("descriptionHtml"))
        loc = j.get("location", "") or ""
        if j.get("isRemote") and "remote" not in loc.lower():
            loc = f"{loc} (Remote)".strip()
        comp = j.get("compensation") or {}
        comp_text = comp.get("compensationTierSummary") or ""
        dept = j.get("department") or j.get("team") or ""
        jobs.append(Job(
            id=f"ashby:{company}:{j['id']}",
            source="ashby",
            company=company,
            title=j.get("title", ""),
            location=loc,
            url=j.get("jobUrl", "") or j.get("applyUrl", ""),
            description=desc.strip(),
            department=dept,
            employment_type_hint=j.get("employmentType", "") or "",
            compensation_text=comp_text,
            remote=True if j.get("isRemote") else None,
            apply_email=extract_apply_email(desc),
            posted_at=j.get("publishedAt"),
        ))
    return jobs


def load_companies() -> dict[str, list[str]]:
    if config.COMPANIES_PATH.exists():
        return json.loads(config.COMPANIES_PATH.read_text(encoding="utf-8"))
    return {"greenhouse": [], "lever": [], "ashby": []}


def _matches_query(job: Job, query: str) -> bool:
    """Word-boundary query match so 'intern' does NOT match 'internal' / 'international'."""
    words = [w for w in re.split(r"\W+", (query or "").lower()) if w]
    if not words:
        return True
    haystack = f"{job.title} {job.department} {job.employment_type_hint} {job.description}".lower()
    title_hay = f"{job.title} {job.department} {job.employment_type_hint}".lower()
    for w in words:
        if w == "intern":
            if re.search(r"\b(?:intern|internship|internships|co[- ]?op|student\s+intern|trainee|graduate|new\s+grad|entry[- ]level|junior|fresher|apprentice)\b", title_hay):
                return True
            if re.search(r"\binternships?\b|\bco[- ]?op\b", haystack):
                return True
            return False
        if re.search(r"\b" + re.escape(w) + r"\b", haystack):
            return True
    return False


def _fetch_lever_paginated(client: httpx.Client, company: str, page_size: int = 100, max_pages: int = 10) -> list[dict]:
    """Fetch all postings for a Lever board using skip/limit pagination."""
    all_rows: list[dict] = []
    for page in range(max_pages):
        r = client.get(
            f"https://api.lever.co/v0/postings/{company}",
            params={"mode": "json", "limit": page_size, "skip": page * page_size},
        )
        r.raise_for_status()
        batch = r.json()
        if not isinstance(batch, list) or not batch:
            break
        all_rows.extend(batch)
        if len(batch) < page_size:
            break
    return all_rows


def search_with_stats(
    query: str = "",
    sources: list[str] | None = None,
    limit: int = 100,
) -> tuple[list[Job], list[str], dict[str, int]]:
    """Fetch jobs across all configured sources.
    Returns (jobs, errors, fetched_per_source). Each board fails independently.
    """
    sources = [s.strip().lower() for s in (sources or ["remotive", "greenhouse", "lever", "ashby"]) if s.strip()]
    jobs: list[Job] = []
    errors: list[str] = []
    per_source: dict[str, int] = {s: 0 for s in sources}
    companies = load_companies()

    with httpx.Client(timeout=20, headers=HEADERS, follow_redirects=True) as client:
        if "remotive" in sources:
            try:
                r = client.get("https://remotive.com/api/remote-jobs", params={"search": query, "limit": limit})
                r.raise_for_status()
                batch = parse_remotive(r.json())
                per_source["remotive"] += len(batch)
                jobs.extend(batch)
            except Exception as e:  # noqa: BLE001
                errors.append(f"remotive: {e}")

        if "greenhouse" in sources:
            for board in _dedupe_slugs(companies.get("greenhouse", [])):
                try:
                    r = client.get(
                        f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs",
                        params={"content": "true"},
                    )
                    r.raise_for_status()
                    batch = parse_greenhouse(board, r.json())
                    per_source["greenhouse"] += len(batch)
                    jobs.extend(batch)
                except Exception as e:  # noqa: BLE001
                    errors.append(f"greenhouse/{board}: {e}")

        if "lever" in sources:
            for company in _dedupe_slugs(companies.get("lever", [])):
                try:
                    rows = _fetch_lever_paginated(client, company)
                    batch = parse_lever(company, rows)
                    per_source["lever"] += len(batch)
                    jobs.extend(batch)
                except Exception as e:  # noqa: BLE001
                    errors.append(f"lever/{company}: {e}")

        if "ashby" in sources:
            for company in _dedupe_slugs(companies.get("ashby", [])):
                try:
                    r = client.get(f"https://api.ashbyhq.com/posting-api/job-board/{company}")
                    r.raise_for_status()
                    batch = parse_ashby(company, r.json())
                    per_source["ashby"] += len(batch)
                    jobs.extend(batch)
                except Exception as e:  # noqa: BLE001
                    errors.append(f"ashby/{company}: {e}")

    if (query or "").strip():
        jobs = [j for j in jobs if _matches_query(j, query)]
    return jobs, errors, per_source


def search(query: str = "", sources: list[str] | None = None, limit: int = 100) -> tuple[list[Job], list[str]]:
    """Backwards-compatible wrapper returning (jobs, errors)."""
    jobs, errors, _ = search_with_stats(query=query, sources=sources, limit=limit)
    return jobs, errors
