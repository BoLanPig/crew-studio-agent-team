# Crew Studio Interaction Repair SDD

## Goal
Fix Crew Studio chat upload and execution visibility so a user can send files cleanly, drag files into the conversation surface, and see transient agent execution state near the composer.

## Scope
- Clear pending upload chips as soon as a chat turn is submitted.
- Allow direct file drag/drop into the conversation panel.
- Add a chat-local status bar that shows which agent is doing which task while a chat turn is running, then hides after completion or failure.
- Diagnose visible Crew Studio/runtime errors and OMX workflow availability from the current Codex App surface.

## Non-Goals
- No broad redesign of the dashboard.
- No new package dependencies.
- No full repair of existing mojibake text outside touched interaction surfaces.
- No destructive cleanup of existing `.omx` state.

## Acceptance Criteria
- Existing dashboard contract tests remain green.
- New static contract checks cover drag/drop wiring, immediate attachment clearing, and chat status DOM.
- Browser verification shows no console/page errors on load.
- Dragging a file onto the chat surface uploads it and renders a pending attachment chip.
- Sending a message clears pending attachment chips without waiting for the model response.
- Chat status appears while `/api/chat` is pending and hides after completion.
