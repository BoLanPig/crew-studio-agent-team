# Memory Rollup

## Durable Learnings
- Crew Studio chat interaction lives in `dashboard/app.js`; upload state is `pendingAttachments`.
- Drag/drop should target `#conversationDropZone` and reuse `uploadFiles`.
- Chat-specific progress belongs in `#chatExecutionStatus`, separate from the global run status strip.
- Async upload results should only render pending chips if the active conversation still matches the conversation captured at upload start.
- Clear pending attachments at submit time, not after `/api/chat` completes, to avoid stale chips during long-running turns or failures.
- Browser Plugin evaluate can inspect DOM but may not expose constructors such as `File`, `DataTransfer`, or `Event`; use DevTools MCP for drag/drop browser scripts.
- In Codex App outside tmux, `ultragoal` CLI artifacts are usable but interactive Codex goal tools may be unavailable.

## Follow-Up Candidates
- Repair mojibake across `dashboard/index.html`, `dashboard/app.js`, and `dashboard/server.py` as a separate text-encoding cleanup with screenshot review.
- Add a first-class browser/e2e test harness if this dashboard becomes a maintained product surface.
- Investigate OMX Windows JSON argument handling for `omx state clear --input`.
- Run `omx setup --merge-agents` or `omx setup --force` only if the user wants to refresh OMX config entries and accept setup changes.
