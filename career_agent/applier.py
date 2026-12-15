"""Submission. Email only when permitted; everything else is handed to you with a ready package.
Real sending needs BOTH dry_run=False AND the environment variable CAREER_AGENT_LIVE=1."""
from __future__ import annotations
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path

from . import config, db
from .models import Job, Profile


def build_email(job: Job, profile: Profile, out_dir: Path) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = f"Application: {job.title} – {profile.candidate.full_name}"
    msg["From"] = profile.candidate.contact.email or ""
    msg["To"] = job.apply_email or ""
    msg.set_content((out_dir / "cover_letter.md").read_text(encoding="utf-8"))
    for name in ("resume.md",):
        p = out_dir / name
        if p.exists():
            msg.add_attachment(p.read_bytes(), maintype="text", subtype="markdown", filename=name)
    resume_pdf = Path(profile.resume.path) if profile.resume else None
    if resume_pdf and resume_pdf.suffix.lower() == ".pdf":
        msg.add_attachment(resume_pdf.read_bytes(), maintype="application", subtype="pdf",
                           filename=f"{profile.candidate.full_name.replace(' ', '_')}_Resume.pdf")
    return msg


def apply(app_id: int, profile: Profile, dry_run: bool = True) -> dict:
    app = db.get_application(app_id)
    if not app:
        return {"ok": False, "error": "unknown application"}
    job = db.get_job(app["job_id"])
    out_dir = Path(app["out_dir"])
    if app["status"] != "approved":
        return {"ok": False, "error": f"status is {app['status']}; must be 'approved' first"}
    if app["method"] == "manual" or not job.apply_email:
        db.set_status(app_id, "needs_manual", "apply by hand using the prepared package")
        return {"ok": True, "action": "manual", "open": job.url, "package": str(out_dir),
                "next": "Apply on the site, then call mark_applied."}
    gaps = profile.critical_gaps()
    if gaps:
        return {"ok": False, "error": "profile has critical gaps", "gaps": gaps}
    if db.submitted_today() >= profile.policy.max_applications_per_day:
        return {"ok": False, "error": "daily application cap reached"}
    msg = build_email(job, profile, out_dir)
    if dry_run:
        return {"ok": True, "action": "dry_run", "to": job.apply_email, "subject": msg["Subject"],
                "note": "Nothing was sent. Call apply with dry_run=False and CAREER_AGENT_LIVE=1 to send."}
    if not config.live_sending_enabled():
        return {"ok": False, "error": "Live sending disabled. Set CAREER_AGENT_LIVE=1 to allow it."}
    try:
        host, user, pw = os.environ["SMTP_HOST"], os.environ["SMTP_USER"], os.environ["SMTP_PASS"]
        with smtplib.SMTP_SSL(host, int(os.environ.get("SMTP_PORT", "465"))) as s:
            s.login(user, pw)
            s.send_message(msg)
    except Exception as e:  # noqa: BLE001
        db.set_status(app_id, "failed", str(e))
        return {"ok": False, "error": f"send failed: {e}"}
    db.set_status(app_id, "submitted", f"emailed {job.apply_email}")
    return {"ok": True, "action": "sent", "to": job.apply_email}
