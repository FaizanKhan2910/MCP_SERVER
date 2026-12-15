"""Paths and runtime switches. Override the data folder with CAREER_AGENT_HOME."""
from __future__ import annotations
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("CAREER_AGENT_HOME", ROOT / "data"))
PROFILE_PATH = DATA / "candidate_profile.json"
COMPANIES_PATH = DATA / "companies.json"
DB_PATH = DATA / "agent.db"
OUT_DIR = DATA / "out"
RESUME_DIR = DATA / "resumes"
HISTORY_DIR = DATA / "profile_history"


def ensure_dirs() -> None:
    for d in (DATA, OUT_DIR, RESUME_DIR, HISTORY_DIR):
        d.mkdir(parents=True, exist_ok=True)


def live_sending_enabled() -> bool:
    """Real emails are sent only when CAREER_AGENT_LIVE=1 is set in the environment."""
    return os.environ.get("CAREER_AGENT_LIVE") == "1"
