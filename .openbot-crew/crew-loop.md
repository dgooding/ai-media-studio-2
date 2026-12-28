# OpenBot Crew Loop — Orchestrator-led, parallel free models

Daniel approved (2026-12-27): use free models to speed things up, with an **Orchestrator** bot assigning cycles. Charter: `.openbot-crew/orchestrator.md` (OpenBot UI: Gemini Neon High; OpenCode fallback: free DeepSeek).

0. **Orchestrate** — Orchestrator assigns non-overlapping parallel scopes: Builder (Qwen4 writer), Tester (Qwen4 verify), Reviewer (Gemini, read-only), Overflow DeepSeek (backend/API audit), Overflow Nemotron (UI/test-gap audit). Overflow is read-only unless delegated a scoped non-overlapping fix.
1. **Audit** — Review `OPENBOT_CREW_LOG.md`, repo code, and tests to identify the single highest-value bug or improvement (excluding identity-lock work).
2. **Builder fix** — Apply a minimal surgical fix on branch `openbot-crew-20261227` (`.openbot-crew/builder.md`).
3. **Tester verify** — Run full syntax checks, 0px `border-radius` invariant, full unittest suite, and capture UI screenshots at desktop (`1440x900`) and narrow (`880x900`) with zero console/page errors (`.openbot-crew/tester.md`).
4. **Reviewer sign-off** — Read-only review of diff, tests, and screenshots; must output `APPROVED` before committing (`.openbot-crew/reviewer.md`).
5. **Local commit** — Stage only the cycle's intended files and commit locally on `openbot-crew-20261227`.
6. **Log** — Append cycle summary (date, finding, files changed, commit SHA, test count/results, screenshot paths, reviewer verdict) to `OPENBOT_CREW_LOG.md`.
7. **Repeat** — Push to remote **only** after tests + screenshots are verified and Daniel explicitly authorizes pushing.

## Constraints
- Provider/model: Builder/Tester stay local oMLX **`omlx/Qwen4-35B-A3B-oQ6e-mtp`** (explicitly **NOT** NemoChonk). Reviewer + Orchestrator in OpenBot UI: Gemini Neon High (Google sign-in). Overflow: OpenCode free `opencode/deepseek-v4.1-flash-free` + `opencode/nemotron-3.5-lightning-free` (daily caps unpublished; Nemotron/NVIDIA trial is logged). NVIDIA NIM + Gemini API provider entries in `opencode.json` reference `{env:NVIDIA_API_KEY}` / `{env:GEMINI_API_KEY}` only — no keys in repo, Daniel enters keys on the Mac.
- No paid signups or paid cloud APIs. No private/personal/health/financial data or secrets to free cloud models.
- No `muse-mcp`.
- Preserve uncommitted-snapshot backup tags (`backup/studio-ui-20261227`, `backup/wip-identity-lock-20261227`) and all `*.bak-20261227-*` files.
- Do not touch or resume identity-lock work.
