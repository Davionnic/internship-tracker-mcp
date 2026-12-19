# Internship Tracker MCP Server

A [Model Context Protocol](https://modelcontextprotocol.io) server that lets AI
assistants such as Claude Desktop work with the
[internship application tracker](https://github.com/Davionnic/internship-application-tracker)
API: list and search applications, and filter them by status.

## Tools

| Tool | What it does |
| --- | --- |
| `list_applications` | List applications, optionally filtered by `status` or a search `query` (company, role, notes), sorted by `sort_by` / `order`, and limited with `limit`. Returns `total_matching`, `returned` and `applications`. |

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `TRACKER_BASE_URL` | `http://127.0.0.1:8000` | Base URL of the tracker API |
| `TRACKER_API_KEY` | unset | Optional; sent as `Authorization: Bearer <key>` |
| `TRACKER_TIMEOUT` | `10` | Request timeout in seconds |

## Development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```
