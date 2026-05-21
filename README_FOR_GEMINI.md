# Crew Studio Frontend Refactor Context

This repository contains the full CrewAI workspace plus the local Crew Studio dashboard.

Primary frontend files:

- `dashboard/index.html`
- `dashboard/app.js`
- `dashboard/styles.css`

Local preview and API context:

- `dashboard/server.py`
- `dashboard/test_dashboard_contract.py`
- `start-dashboard.ps1`
- `start-dashboard.bat`
- `.omx/crew_studio_state.json`
- `.omx/crew_studio_uploads/`

To preview locally on Windows:

```powershell
.\start-dashboard.ps1
```

Or run directly:

```powershell
uv run python dashboard/server.py --host 127.0.0.1 --port 8765 --open
```

The frontend fetches data from these endpoints:

- `/api/app`
- `/api/status`
- `/api/runs/{id}`
- `/api/conversations/{id}`
- `/api/chat`
- `/api/uploads`

Refactor constraint: keep the API contract compatible unless `dashboard/server.py` and `dashboard/test_dashboard_contract.py` are updated together.
