# Tech Scout

## Existing Stack
- `dashboard/server.py`: Python stdlib `ThreadingHTTPServer`, JSON endpoints, multipart upload handling, local CLI routing.
- `dashboard/index.html`: static shell.
- `dashboard/app.js`: vanilla JavaScript state/render layer.
- `dashboard/styles.css`: static CSS, no build step.
- `dashboard/test_dashboard_contract.py`: unittest-based contract and static frontend assertions.

## Tool Choices
- Keep vanilla JavaScript; no frontend framework or dependency added.
- Use existing `/api/uploads` multipart endpoint for drag/drop upload.
- Use existing `chatLifecycleEvents` and status taxonomy for chat status text.
- Use `mcp__chrome_devtools__` browser verification after local server startup.

## Constraints
- Existing worktree is dirty and dashboard files are untracked; preserve unrelated content.
- Current Codex App surface is outside tmux, so OMX runtime features such as team/hud/question are partially unavailable.
- `get_goal/create_goal/update_goal` are not available in this surface, so Ultragoal is tracked through CLI artifacts and evidence rather than interactive Codex goal mutation.
