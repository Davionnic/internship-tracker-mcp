# Internship Tracker MCP Server

A [Model Context Protocol](https://modelcontextprotocol.io) server that lets AI
assistants such as Claude Desktop work with the
[internship application tracker](https://github.com/Davionnic/internship-application-tracker)
API: list and search applications, filter them by status, and look up a single application, add new applications, and update them.

## Tools

| Tool | What it does |
| --- | --- |
| `list_applications` | List applications, optionally filtered by `status` or a search `query` (company, role, notes), sorted by `sort_by` / `order`, and limited with `limit`. Returns `total_matching`, `returned` and `applications`. |
| `get_application` | Get one application by `application_id`. Set `include_contacts` to also return its recruiter contacts. Reports a not-found error for unknown ids. |
| `add_application` | Add an application with `company` and `role` (required), plus optional `link`, `date_applied`, `status`, `notes`, `deadline` and `follow_up_date`. Dates are `YYYY-MM-DD`. Returns the stored record. |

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
| `update_application` | Change some fields of an application by `application_id`; fields left out stay unchanged. `clear_fields` empties optional fields such as `deadline` or `notes`. Returns the updated record. |
