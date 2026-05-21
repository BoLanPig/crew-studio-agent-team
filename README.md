# Crew Studio Agent Team

This repository is the full local Crew Studio workspace prepared for Gemini frontend refactoring.

It is not a GitHub fork of `crewAIInc/crewAI`. The repository is independent under `BoLanPig/crew-studio-agent-team`, but the codebase still includes the upstream CrewAI project because the local Crew Studio dashboard was built inside that workspace.

## Gemini Entry Points

Primary frontend files:

- `dashboard/index.html`
- `dashboard/app.js`
- `dashboard/styles.css`

Dashboard backend and API contract:

- `dashboard/server.py`
- `dashboard/test_dashboard_contract.py`
- `start-dashboard.ps1`
- `start-dashboard.bat`

Runtime page context included for parity with the current local page:

- `.omx/crew_studio_state.json`
- `.omx/crew_studio_uploads/`
- `dashboard/screenshots/`
- `dashboard/baseline-fullpage.png`
- `dashboard/fixed-fullpage.png`

Additional handoff notes:

- `README_FOR_GEMINI.md`
- `docs/crew-studio-video-analysis.md`
- `omx_wiki/crew-studio-dashboard-architecture.md`
- `omx_wiki/crew-studio-verification-evidence.md`

## Local Preview

On Windows:

```powershell
.\start-dashboard.ps1
```

Or run the server directly:

```powershell
uv run python dashboard/server.py --host 127.0.0.1 --port 8765 --open
```

The frontend fetches data from:

- `/api/app`
- `/api/status`
- `/api/runs/{id}`
- `/api/conversations/{id}`
- `/api/chat`
- `/api/uploads`

## Refactor Constraint

Keep the dashboard API contract compatible unless `dashboard/server.py` and `dashboard/test_dashboard_contract.py` are updated together.

The original upstream CrewAI README is preserved at `README_CREWAI_UPSTREAM.md`.
