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
