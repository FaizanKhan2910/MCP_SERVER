import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    """Each test gets its own copy of the data folder, so real data is never touched."""
    src = Path(__file__).resolve().parents[1] / "data"
    dst = tmp_path / "data"
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("agent.db", "out", "resumes", "profile_history"))
    monkeypatch.setenv("CAREER_AGENT_HOME", str(dst))
    from career_agent import config
    for name, rel in [("DATA", ""), ("PROFILE_PATH", "candidate_profile.json"), ("COMPANIES_PATH", "companies.json"),
                      ("DB_PATH", "agent.db"), ("OUT_DIR", "out"), ("RESUME_DIR", "resumes"),
                      ("HISTORY_DIR", "profile_history")]:
        monkeypatch.setattr(config, name, dst / rel if rel else dst)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("CAREER_AGENT_LIVE", raising=False)
    config.ensure_dirs()
