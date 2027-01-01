# Internship Tracker MCP Server

A [Model Context Protocol](https://modelcontextprotocol.io) server that lets AI
assistants such as Claude Desktop or Antigravity work with the
[internship application tracker](https://github.com/Davionnic/internship-application-tracker)
API. It can list, search, add, update and delete applications, manage recruiter
contacts, and report recorded status history, upcoming deadlines, follow-ups and statistics.

The server talks to MCP clients over stdio and calls the tracker over HTTP.

## Architecture

```mermaid
flowchart LR
    A["MCP client<br/>(Claude Desktop, Antigravity)"] -- "MCP over stdio" --> B
    subgraph B["internship-tracker-mcp"]
        S["server.py<br/>MCP tools, argument schemas"] --> V["validation.py<br/>names, dates, links, emails, NUL"]
        S --> C["client.py<br/>HTTP requests, error messages"]
        K["config.py<br/>environment settings"] --> C
    end
    C -- "HTTP + JSON" --> T["Internship application tracker<br/>(FastAPI + SQLite)"]
```

| Module | Responsibility |
| --- | --- |
| `server.py` | Defines the MCP server and its tools, converts tracker and input errors into tool errors, and starts the stdio server (`main`). |
| `validation.py` | Checks tool arguments against the tracker's own field rules before any request is sent. |
| `client.py` | Async `httpx` client for the tracker API. Turns timeouts, connection failures, HTTP errors, redirects and unexpected responses into readable `TrackerError` messages. |
| `config.py` | Reads `TRACKER_BASE_URL`, `TRACKER_API_KEY` and `TRACKER_TIMEOUT` from the environment. |

## Setup

You need Python 3.11 or newer and a running tracker API.

1. Start the tracker (see its README), for example:

   ```bash
   git clone https://github.com/Davionnic/internship-application-tracker.git
   cd internship-application-tracker
   pip install -r requirements.txt
   uvicorn app.main:app --port 8000
   ```

2. Install this server:

   ```bash
   git clone https://github.com/Davionnic/internship-tracker-mcp.git
   cd internship-tracker-mcp
   python -m venv .venv
   source .venv/bin/activate        # Windows: .venv\Scripts\activate
   pip install -e .
   ```

   This installs the `internship-tracker-mcp` command, which runs the server
   on stdio. You can also start it with `python -m internship_tracker_mcp`.

### Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `TRACKER_BASE_URL` | `http://127.0.0.1:8000` | Base URL of the tracker API |
| `TRACKER_API_KEY` | unset | Optional; sent as `Authorization: Bearer <key>` |
| `TRACKER_TIMEOUT` | `10` | Request timeout in seconds |

Invalid values (a URL that is not http(s), or a timeout that is not a positive
number) make the server exit at startup with a message on stderr.

## Connecting an MCP client

Use the absolute path of the installed command, because desktop apps do not
always see your shell's `PATH`. On Windows it is
`C:\path\to\internship-tracker-mcp\.venv\Scripts\internship-tracker-mcp.exe`.

### Claude Desktop

Add this to `claude_desktop_config.json` (macOS:
`~/Library/Application Support/Claude/claude_desktop_config.json`, Windows:
`%APPDATA%\Claude\claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "internship-tracker": {
      "command": "/absolute/path/to/internship-tracker-mcp/.venv/bin/internship-tracker-mcp",
      "env": {
        "TRACKER_BASE_URL": "http://127.0.0.1:8000"
      }
    }
  }
}
```

Restart Claude Desktop afterwards.

### Antigravity

Open the MCP settings (Agent panel, **...** menu, **MCP Servers**, **Manage MCP
Servers**, **View raw config**) and add the same entry to `mcp_config.json`:

```json
{
  "mcpServers": {
    "internship-tracker": {
      "command": "/absolute/path/to/internship-tracker-mcp/.venv/bin/internship-tracker-mcp",
      "env": {
        "TRACKER_BASE_URL": "http://127.0.0.1:8000"
      }
    }
  }
}
```

If you prefer not to install the package, both clients can instead run the
module directly: set `"command"` to the virtual environment's `python` and
`"args"` to `["-m", "internship_tracker_mcp"]`.

## Tools

Statuses are `applied`, `assessment`, `interview`, `offer`, `rejected` and
`withdrawn`. Dates are `YYYY-MM-DD`. Ids are positive integers.

| Tool | What it does |
| --- | --- |
| `list_applications` | List applications, optionally filtered by `status` or a search `query` (company, role, notes; up to 200 characters), sorted by `sort_by` / `order`, and limited with `limit` (1 to 500). Returns `total_matching`, `returned` and `applications`. |
| `get_application` | Get one application by `application_id`. Set `include_contacts` to also return its recruiter contacts. Reports a not-found error for unknown ids. |
| `get_application_history` | Return the recorded status transitions for one `application_id` (oldest first), with event IDs, previous/new statuses and UTC timestamps. |
| `add_application` | Add an application with `company` and `role` (required), plus optional `link`, `date_applied`, `status` (default `applied`), `notes`, `deadline` and `follow_up_date`. Returns the stored record. |
| `update_application` | Change some fields of an application by `application_id`; fields left out stay unchanged. `clear_fields` empties optional fields (`link`, `date_applied`, `notes`, `deadline`, `follow_up_date`). Returns the updated record. |
| `delete_application` | Delete an application and its contacts by `application_id`. Without `confirm=true` nothing is deleted; the tool shows what would be deleted. |
| `upcoming_deadlines_and_follow_ups` | List overdue and upcoming deadlines and follow-ups for open applications. `days` (0 to 365, default 7) sets how far ahead to look, `kind` is `all`, `deadline` or `follow_up`, and `include_overdue` (default true) controls overdue items. |
| `application_stats` | Summarize all applications: totals per status, open and closed counts, response and offer rates, first and last application dates, and overdue reminders and reminders due in the next 7 days. Takes no arguments. |
| `list_contacts` | List the recruiter contacts of the application `application_id`. |
| `add_contact` | Add a contact to the application `application_id` with `name` (required) and optional `email`, `phone`, `linkedin` and `notes`. Returns the stored contact. |
| `update_contact` | Change some fields of the contact `contact_id`; fields left out stay unchanged. `clear_fields` empties `email`, `phone`, `linkedin` or `notes`. Returns the updated contact. |
| `delete_contact` | Delete the contact `contact_id`. Without `confirm=true` nothing is deleted; the tool shows which contact would be deleted. |

The stats tool requests the tracker’s aggregate endpoint directly: one request
instead of downloading all application records (including private notes) and
reminder details. Older tracker versions that do not implement the endpoint
fall back to the previous two-request calculation. Other API errors are shown
rather than silently falling back.

For example, ask your MCP client: **Show the status timeline for application 42.**
The tool returns `application_id`, `count`, and `events`; each event records when
the status changed, with `previous_status: null` for a newly created application.
An empty history on a supported backend means no transitions have been recorded
since tracking was enabled. An older backend without the endpoint returns an
upgrade hint instead of a fabricated timeline or empty success.

### Input checks and errors

- Company, role and contact names must not be blank. Links and LinkedIn URLs
  must be absolute `http` or `https` URLs, emails must look like addresses, and
  text must not contain NUL characters.
- An update that changes nothing, or that both sets and clears the same field,
  is rejected.
- Tracker problems are reported as tool errors with a readable message: the
  tracker is not running, it timed out, it returned an HTTP error (for example
  404 or 500), or the response is not what the tracker API returns (a redirect,
  an empty body, or non-JSON or unexpected JSON, which usually means
  `TRACKER_BASE_URL` points somewhere else).

## Development

```bash
pip install -e ".[dev]"
pytest
```

The tests use an in-memory stand-in for the tracker API, so they do not need a
running tracker.
