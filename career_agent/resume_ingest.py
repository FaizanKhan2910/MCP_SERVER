"""Read a resume and RECONCILE it with the profile. It never overwrites profile facts."""
from __future__ import annotations
import hashlib
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .models import Profile, ResumeRef
from .vocab import find_terms, norm


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
    if suffix == ".docx":
        try:
            import docx  # python-docx, optional
        except ImportError as e:
            raise RuntimeError("Install python-docx to read .docx, or export the resume to PDF.") from e
        return "\n".join(p.text for p in docx.Document(str(path)).paragraphs)
    return path.read_text(encoding="utf-8", errors="ignore")


def analyze(text: str, profile: Profile) -> dict:
    emails = sorted(set(re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)))
    phones = sorted(set(re.findall(r"(?:\+?91[\s-]?)?[6-9]\d{9}\b", text)))
    github = re.findall(r"(?:https?://)?(?:www\.)?github\.com/[\w-]+", text, re.I)
    linkedin = re.findall(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[\w-]+", text, re.I)
    terms = find_terms(text)
    listed = {norm(s.name) for s in profile.skills}
    c = profile.candidate.contact
    suggestions = {}
    if emails and not c.email:
        suggestions["candidate.contact.email"] = emails[0]
    if phones and not c.phone:
        suggestions["candidate.contact.phone"] = phones[0]
    if github and not c.github:
        suggestions["candidate.contact.github"] = github[0]
    if linkedin and not c.linkedin:
        suggestions["candidate.contact.linkedin"] = linkedin[0]
    return {
        "chars_extracted": len(text),
        "name_found_in_resume": profile.candidate.full_name.lower() in text.lower(),
        "skills_in_resume_not_in_profile": sorted(terms - listed),
        "profile_skills_not_in_resume": sorted(listed - terms),
        "suggested_updates_confirm_with_update_profile": suggestions,
    }


def ingest(path: str, profile: Profile) -> tuple[Profile, dict]:
    src = Path(path).expanduser()
    if not src.exists():
        raise FileNotFoundError(f"Resume not found: {src}")
    config.ensure_dirs()
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    dest = config.RESUME_DIR / f"{digest[:12]}{src.suffix.lower()}"
    shutil.copy2(src, dest)
    report = analyze(extract_text(src), profile)
    ref = ResumeRef(path=str(dest), sha256=digest, imported_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return profile.model_copy(update={"resume": ref}), report
