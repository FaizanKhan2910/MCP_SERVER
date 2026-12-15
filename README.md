# FAIZAN MCP KITCHEN 🍳

A custom [Model Context Protocol](https://modelcontextprotocol.io) (MCP)
server built with Python and the official MCP Python SDK.

## Overview

**FAIZAN MCP KITCHEN** exposes custom tools to MCP-compatible clients
(Claude, Cursor, custom agents, …) through the **Streamable HTTP**
transport.

## Current Tools

| Tool          | Description                                             |
|---------------|---------------------------------------------------------|
| `faizan(a, b)` | Adds two numbers and returns the result **+ 100**       |

Example:

```
faizan(10, 20)
# Output: 130
```

## Tech Stack

- Python 3.11 (pinned in `.python-version`)
- [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) (`mcp[cli]`)
- [uv](https://docs.astral.sh/uv/) for dependency management
- Streamable HTTP transport

## Setup

Clone the repository:

```bash
git clone YOUR_REPOSITORY_URL
cd mymcpserver
```

Install dependencies:

```bash
uv sync
```

## Run

```bash
uv run python mcpserver.py
```

The server listens locally on:

```
http://127.0.0.1:8000
```

MCP endpoint: `/mcp` (Streamable HTTP)

## Transport

This project uses **Streamable HTTP** transport. For remote testing, a
temporary Cloudflare Quick Tunnel can expose the local server over HTTPS —
note the tunnel URL is ephemeral; never hardcode it in code or docs.

## Project Structure

```
mymcpserver/
├── mcpserver.py      # server entry point + tool definitions
├── pyproject.toml    # project metadata & dependencies (uv)
├── uv.lock           # locked dependency versions
├── .python-version   # pinned Python version
├── .gitignore
└── README.md
```

## License

MIT

## Career Agent

Resume-driven job discovery, eligibility checks, tailored resume + cover letter, approval queue and tracked submission, exposed as MCP tools. It never invents facts and never submits without passing the gates.

### First-run checklist
1. `profile_status` – shows what blocks real submissions.
2. `import_resume` with your PDF path – stores it and suggests email/phone/links; confirm with `update_profile`.
3. `update_profile` for: `candidate.contact.email`, `candidate.contact.phone`, `candidate.experience.0.start / end (or current=true) / responsibilities`, `work_authorization.authorized_countries` (e.g. `["India"]`), `preferences.availability_days`.
4. `list_unverified` – for each project claim with unknown owner call `confirm_evidence` (self / team); link skills you can actually demonstrate with `link_evidence`.
5. Put company boards in `data/companies.json` (Greenhouse/Lever slugs), then `search_jobs`.
6. `prepare_application` → read the letter → `approve_application` → `apply` (dry run by default).

### Rules enforced in code
- Reject: senior titles, 2+ yrs required, wrong location, unpaid / below stipend minimum, full-time without your 2028 batch.
- Human review: remote with unclear region, US-only or sponsorship wording, unknown stipend.
- Skills count only if linked to evidence of work **you** did (`owner=self`). Team work can be mentioned, never claimed as a skill.
- Every letter is fact-checked: unbacked technologies, unsupported numbers, "N years experience" are flagged; LLM text that fails is discarded.
- One application per company+title+location. Daily cap. Full audit log in SQLite.
- LinkedIn/Naukri/Indeed/Glassdoor/Internshala are discovery-only: apply by hand (`policy.manual_only_domains`).
- Real emails need `dry_run=False` **and** `CAREER_AGENT_LIVE=1` plus `SMTP_HOST/SMTP_USER/SMTP_PASS`.

### Modes
`preferences.automation`: `approval` (default, you approve each) or `auto` (safe email-method jobs with score ≥ `policy.auto_min_score`, no warnings and no profile gaps are auto-approved). Start with `approval`.

### Optional
`GROQ_API_KEY` (+ `GROQ_MODEL`) enables LLM-written letters; otherwise a template is used.
