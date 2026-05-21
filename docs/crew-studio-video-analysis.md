# Crew Studio Video Analysis

## Source

- Short link: https://v.douyin.com/hEfoiSR35Xg/
- Canonical video id: `7588500039253757224`
- Title: `CREW - AI创业团队协作平台`
- Author: `阳仔AI技术支持`
- Observed metadata: 31.9s, 1280x720, H.264/AAC, published 2025-12-27.

Direct desktop playback and the temporary media URL can be blocked or expire, so the implementation is grounded in the mobile SSR metadata, redirect chain, extracted frame summary from the research subagent, and visible UI signals.

## Frame And Timeline Understanding

- 0-4s: The title and brand signal establish `CREW` as an AI创业团队协作平台 rather than a generic chatbot.
- 4-8s: The workbench layout appears as a three-column operator console: department tree, agent cards, and conversation/report panel.
- 8-13s: The inspiration center drives the primary entry point with a carousel, progress counter, and one-click delegation.
- 13-19s: The department tree and role cards emphasize startup-company structure: product, design, engineering, marketing, project, operations, testing, and special/review functions.
- 19-25s: The collaboration flow is handoff-oriented: an idea or goal is assigned to a role, the role preserves context, and adjacent departments can continue the work.
- 25-32s: The platform value is summarized through model selection, skill/tool coverage, run history, event timeline, and structured report output.

## Product Signals Implemented

- Three-column operator workbench: department tree, agent cards, and active conversation/report area.
- Inspiration center with daily idea carousel, progress count, and one-click delegation.
- Eight departments: product, design, engineering, marketing, project, operations, testing, special.
- Agent cards with avatar, department label, model hint, intro, and active selection state.
- Multi-agent chat surface with role-specific responses and context handoff.
- Structured report viewer for long market/product/implementation reports.
- Model settings for Auto, DeepSeek, Claude, and GPT-4o.
- Skill coverage gate: at least 10 total skills, at least 3 agency-class skills, and at least one large workflow skill.
- Local run timeline and artifact persistence under `.omx/crew_studio_state.json`.

## Skill Coverage Used

- Large workflow skills: `ultragoal`, `team`, `ralplan`.
- Agency/studio skills: `ai-agent-ml-studio`, `frontend-product-studio`, `software-engineering-studio`, `product-strategy-studio`, `design-brand-studio`, `marketing-growth-studio`, `project-delivery-studio`, `evaluation-benchmark-studio`, `security-compliance-studio`, `data-analytics-studio`, `research-knowledge-studio`, `devops-sre-delivery-studio`, `automation-governance-studio`.
- MCP surfaces used: goal tools, memory, wiki, state, code-intel, fetch, browser, node runtime, shell execution.
- Subagents used: research/video synthesis, architecture blueprint, code/security review, architecture final review, and final verifier gate.

## Verification Snapshot

- API skill gate: 16 total skills, 13 agency-class skills, 3 large workflow skills, 16 MCP-covered skills.
- Static and API checks: `ruff`, Python compile, `node --check`, and 12 dashboard contract tests pass.
- Browser: `http://127.0.0.1:8767/` rendered 17 agents, 16 skills, coverage `PASS`, and no mojibake.
- Run creation: start button increased the run count, created 6 events, and rendered 1 markdown artifact with CrewAI mapping.
- Hardening: POST routes require a per-process token, JSON content type, and loopback Origin/Host; GET routes require loopback Host; JSON bodies and stored runs/artifacts are capped.
