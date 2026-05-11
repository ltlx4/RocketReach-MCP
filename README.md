# RocketReach MCP Server

An [MCP](https://modelcontextprotocol.io/) server that exposes the [RocketReach](https://rocketreach.co/) v2 API to Claude (and any other MCP client). Runs in Docker Compose under WSL; Claude on the Windows host connects via `wsl.exe` + `docker exec`.

| Tool | Endpoint | What it does |
| --- | --- | --- |
| `search_people` | `POST /api/v2/person/search` | Find people by name, employer, title, location. No contact info. |
| `lookup_person` | `GET /api/v2/person/lookup` | Enrich a profile with verified emails / phones. Costs credits. |
| `lookup_company` | `GET /api/v2/company/lookup` | Get firmographics: size, revenue, industry, HQ. |

## Prerequisites

- Windows with WSL 2 (Ubuntu)
- Docker Desktop with the WSL integration enabled, or Docker Engine installed inside the WSL distro
- A RocketReach API key — [get one here](https://rocketreach.co/api)

## Setup (run inside WSL)

```bash
git clone https://github.com/<your-org>/rocketreach-mcp.git
cd rocketreach-mcp
cp .env.example .env          # then edit .env and paste your real key
docker compose up -d --build
```

Verify the container is running and the key is injected:

```bash
docker compose ps
docker compose exec rocketreach-mcp env | grep ROCKETREACH
```

To rebuild after code changes:

```bash
docker compose up -d --build
```

## Connect to Claude (Windows host)

Add this to your MCP client config (e.g. `%APPDATA%\Claude\claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "rocketreach": {
      "command": "wsl.exe",
      "args": [
        "-d", "Ubuntu",
        "bash", "-c",
        "docker exec -i rocketreach-mcp1 python -u /app/rocketreach_mcp.py"
      ]
    }
  }
}
```

Notes:

- Replace `Ubuntu` with your distro name if different (`wsl.exe -l -v` to list).
- `rocketreach-mcp1` is the container name (set in `docker-compose.yml`).
- The API key lives inside the container — no need to repeat it here.

Restart Claude and the three tools will appear.

## Tool reference

**`search_people`** — at least one filter required. Accepts `name`, `current_employer`, `title`, `location` (each `str` or `list[str]`), plus optional `radius_miles`, `start` (1-based offset), `page_size` (max 100). Prefix a value with `-` to exclude (e.g. `title=["Engineer", "-Senior"]`).

**`lookup_person`** — `identifier` plus `lookup_type` ∈ `id` | `linkedin_url` | `email` | `name_employer` | `npi`. For `name_employer`, pass `identifier` as `"Full Name|Company"`.

**`lookup_company`** — `identifier` plus `lookup_type` ∈ `domain` | `name` | `linkedin_url` | `ticker` | `id`. Domain lookups are the most accurate.

All tools return either the data dict or `{"error": "...", "details": ...}`. Common errors mapped: 401 (bad key), 402 (out of credits), 403 (plan), 429 (rate limit).

## Troubleshooting

- **`docker exec` fails with "no such container"** — run `docker compose up -d` in WSL first. The container must be running before Claude connects.
- **Tools return "RocketReach API key not configured"** — `docker compose exec rocketreach-mcp env | grep ROCKETREACH` should show your key. If empty, check `.env` is next to `docker-compose.yml` and re-run `docker compose up -d`.
- **Connecting from Windows hangs** — confirm `wsl.exe -d Ubuntu bash -c "docker ps"` works from PowerShell. If not, fix WSL/Docker first; Claude can't reach the container until that command succeeds.

## References

- [RocketReach API docs](https://docs.rocketreach.co/reference/rocketreach-api) · [People Search](https://docs.rocketreach.co/reference/people-search-api) · [People Lookup](https://docs.rocketreach.co/reference/people-lookup-api) · [Company Lookup](https://docs.rocketreach.co/reference/company-lookup-api)
- [Model Context Protocol](https://modelcontextprotocol.io/)

## License

MIT