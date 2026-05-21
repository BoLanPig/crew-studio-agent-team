---
title: "Crew Studio Dashboard Architecture"
tags: ["dashboard", "control-plane", "crewai", "agent-team"]
created: 2026-05-19T20:20:06.540Z
updated: 2026-05-19T20:20:06.540Z
sources: ["dashboard/server.py", "dashboard/index.html", "subagent architecture report"]
links: []
category: architecture
confidence: medium
schemaVersion: 1
---

# Crew Studio Dashboard Architecture

Crew Studio is implemented as a local-first static dashboard plus Python stdlib API server. It preserves existing status/config/chat/run endpoints and adds app/reference/team/workflow/skill/inspiration/run/artifact endpoints. Runtime state is stored under .omx/crew_studio_state.json so source files stay clean while runs remain replayable locally.
