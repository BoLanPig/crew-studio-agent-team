# Integration Notes

## Implementation Summary
- Added a chat-local execution status bar above the message list in `dashboard/index.html`.
- Added drag/drop upload handling on `#conversationDropZone` in `dashboard/app.js`.
- Cleared pending attachment chips immediately when a chat turn is submitted, before waiting for `/api/chat`.
- Bound async upload results to the conversation active at upload start, so switching conversations mid-upload does not leak chips into the new input box.
- Kept chat-turn status local to `#chatExecutionStatus`; transient chat playback no longer updates the global run status strip or agent activity board.
- Kept the existing upload endpoint and attachment metadata flow unchanged.
- Added responsive/status styling in `dashboard/styles.css`.
- Added static contract assertions in `dashboard/test_dashboard_contract.py`.

## Browser Evidence
- DevTools MCP verified the full flow on `http://127.0.0.1:8767/`:
  - Initial chat status hidden.
  - Dropping `dropped.txt` applies `drag-over` and renders one pending attachment chip.
  - Submitting clears pending attachment chips immediately.
  - Chat status becomes visible while work is pending.
  - Chat status hides after completion.
  - Send button returns to `发送`.
  - Assistant message is appended.
- Console check: no `error` or `warn` messages found.
- Screenshot: `dashboard/screenshots/crew-studio-chat-upload-status.png`.
- Final post-review DevTools MCP regression on `http://127.0.0.1:8767/` returned `ok: true`:
  - Served `app.js` contains the upload conversation drift guard.
  - Drag/drop still uploads `final-qa.txt`.
  - Submit clears pending chips immediately.
  - Chat status shows during the pending turn and hides after completion.
  - Global run strip stayed unchanged before/during/after the chat turn.
  - Console check found no `error` or `warn` messages.
- Final screenshot: `dashboard/screenshots/crew-studio-chat-upload-status-final.png`.
- Post-review regression added after architecture `WATCH` feedback:
  - `startChatStatusPlayback` and `sendChatMessage` must not call `updateRunStatus` or `renderAgentActivity`.
  - `uploadFiles` must capture `conversationIdAtUploadStart` and guard against active conversation drift.

## Crew Studio Diagnostics
- `/api/diagnostics` returned OK for:
  - `git status --short --branch`
  - `git remote -v`
  - `uv run python --version` -> Python 3.13.12
  - `uv run crewai --version` -> crewai 1.14.5
- Server was started for browser QA with `CREW_STUDIO_LOCAL_EXECUTION=0` on `127.0.0.1:8767`.

## OMX Workflow Diagnosis
- `omx list --json` reports `ultrawork`, `ultragoal`, and `ultraqa` as active skills.
- `omx ultragoal complete-goals` works and prints the expected aggregate-goal handoff for `G001-crew-studio-conversation-supports-up`.
- Current blocker is the execution surface, not missing skills:
  - This Codex App session is outside tmux and does not expose interactive `get_goal/create_goal/update_goal` tools.
  - Without a fresh `get_goal` snapshot, `omx ultragoal checkpoint` should not be called for G001.
  - `omx team`, `omx hud`, and `omx question` need attached tmux OMX CLI shell or preserved bridge.
- `omx doctor` warnings:
  - Windows explore harness is not ready because its allowlist runtime relies on POSIX sh/bash wrappers; use `omx sparkshell` or configure `OMX_EXPLORE_BIN`.
  - `config.toml` has no OMX entries yet; `omx setup --force` can refresh if desired.
  - Legacy `~/.agents/skills` exists alongside canonical `~/.codex/skills`, which can make skills appear duplicated.
- `omx status` showed stale `ultrawork: inactive (phase: verification)`. Attempts to clear it via `omx state clear --input ... --json` hit Windows JSON argument quoting issues; no manual state deletion was performed.

## Skills Applied
- Workflow/runtime: `ultragoal`, `ultrawork`, `ultraqa`, `ai-slop-cleaner`, `code-review`.
- Agency/suite: `agentic-execution-command-center`, `agent-command-center-ui`, `frontend-product-studio`, `software-engineering-studio`, `evaluation-benchmark-studio`, `gstack-qa-delivery`, `devops-sre-delivery-studio`, `design-brand-studio`, `automation-governance-studio`, `security-compliance-studio`, `research-knowledge-studio`.
- Large suite coverage: `software-engineering-studio` and `frontend-product-studio`.
