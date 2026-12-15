"""Load / save / edit the profile. Every save snapshots the previous version."""
from __future__ import annotations
import json
import re
import shutil
from datetime import datetime, timezone
from typing import Any

from . import config
from .models import Evidence, Profile, Skill
from .vocab import norm

EDITABLE_ROOTS = {"candidate", "preferences", "work_authorization", "policy"}


def load() -> Profile:
    with open(config.PROFILE_PATH, encoding="utf-8") as f:
        return Profile.model_validate(json.load(f))


def save(profile: Profile) -> Profile:
    config.ensure_dirs()
    if config.PROFILE_PATH.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        shutil.copy2(config.PROFILE_PATH, config.HISTORY_DIR / f"profile_v{profile.version}_{stamp}.json")
    profile = profile.model_copy(update={"version": profile.version + 1})
    tmp = config.PROFILE_PATH.with_suffix(".tmp")
    tmp.write_text(profile.model_dump_json(indent=2), encoding="utf-8")
    tmp.replace(config.PROFILE_PATH)
    return profile


def set_path(profile: Profile, path: str, value: Any) -> Profile:
    """Set a dotted path like 'candidate.contact.email' or 'candidate.experience.0.start'.
    A trailing '-' appends to a list: 'candidate.experience.-'. Result is re-validated."""
    parts = path.split(".")
    if parts[0] not in EDITABLE_ROOTS:
        raise ValueError(f"Only these sections are editable here: {sorted(EDITABLE_ROOTS)}. "
                         "Use the evidence tools for skills/evidence.")
    data = profile.model_dump()
    cur: Any = data
    for key in parts[:-1]:
        cur = cur[int(key)] if isinstance(cur, list) else cur[key]
    last = parts[-1]
    if isinstance(cur, list):
        if last == "-":
            cur.append(value)
        else:
            cur[int(last)] = value
    else:
        if last not in cur:
            raise KeyError(f"Unknown field {path!r}")
        cur[last] = value
    return Profile.model_validate(data)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40] or "claim"


def add_evidence(profile: Profile, claim: str, kind: str, project: str | None,
                 owner: str, verification: str = "reported", url: str | None = None) -> tuple[Profile, str]:
    base = f"e_{_slug(project or claim)}"
    ids = {e.id for e in profile.evidence}
    eid, n = base, 2
    while eid in ids:
        eid, n = f"{base}_{n}", n + 1
    ev = Evidence(id=eid, claim=claim, kind=kind, project=project, owner=owner,
                  verification=verification, url=url)
    data = profile.model_dump()
    data["evidence"].append(ev.model_dump())
    return Profile.model_validate(data), eid


def link_evidence(profile: Profile, skill: str, evidence_id: str, category: str = "other") -> Profile:
    if evidence_id not in profile.evidence_by_id():
        raise KeyError(f"Unknown evidence id {evidence_id!r}")
    data = profile.model_dump()
    for s in data["skills"]:
        if norm(s["name"]) == norm(skill):
            if evidence_id not in s["evidence_ids"]:
                s["evidence_ids"].append(evidence_id)
            break
    else:
        data["skills"].append(Skill(name=skill, category=category, evidence_ids=[evidence_id]).model_dump())
    return Profile.model_validate(data)


def confirm_evidence(profile: Profile, evidence_id: str, owner: str | None = None,
                     verification: str | None = None, claim: str | None = None) -> Profile:
    data = profile.model_dump()
    for e in data["evidence"]:
        if e["id"] == evidence_id:
            if owner:
                e["owner"] = owner
            if verification:
                e["verification"] = verification
            if claim:
                e["claim"] = claim
            return Profile.model_validate(data)
    raise KeyError(f"Unknown evidence id {evidence_id!r}")
