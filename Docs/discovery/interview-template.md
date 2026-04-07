# Discovery interview script (target: 20 interviews)

**Goal:** Validate that multi-agent builders feel “LLM eval is too expensive” without prompting.

## Intro (2 min)

- Role, stack (LangGraph / AutoGen / CrewAI / custom).
- How they observe agent failures today.

## Core (15 min)

1. Walk through a recent incident (loops, tool misuse, cost spike).
2. What would they pay for automated quality signals without extra LLM calls?
3. MCP / A2A: traceability across tool boundaries — pain level 1–5.

## Close (3 min)

- Would they star an OSS repo that solves hybrid eval + tracing?
- Consent to anonymized notes in `interview-notes.md`.

## Pass criteria (Week 10 checkpoint)

- “LLM eval too expensive” arises **unprompted** in ≥60% of interviews.
