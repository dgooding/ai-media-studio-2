# OpenBot 3-Agent Crew Loop

1. **Audit** — Review `OPENBOT_CREW_LOG.md`, repo code, and tests to identify the single highest-value bug or improvement (excluding identity-lock work).
2. **Builder fix** — Apply a minimal surgical fix on branch `openbot-crew-20261227` (`.openbot-crew/builder.md`).
3. **Tester verify** — Run full syntax checks, 0px `border-radius` invariant, full unittest suite, and capture UI screenshots at desktop (`1440x900`) and narrow (`880x900`) with zero console/page errors (`.openbot-crew/tester.md`).
4. **Reviewer sign-off** — Read-only review of diff, tests, and screenshots; must output `APPROVED` before committing (`.openbot-crew/reviewer.md`).
5. **Local commit** — Stage only the cycle's intended files and commit locally on `openbot-crew-20261227`.
6. **Log** — Append cycle summary (date, finding, files changed, commit SHA, test count/results, screenshot paths, reviewer verdict) to `OPENBOT_CREW_LOG.md`.
7. **Repeat** — Push to remote **only** after tests + screenshots are verified and Daniel explicitly authorizes pushing.

## Constraints
- Provider/model: existing OpenCode (`opencode-cli` v2.5.1) + local oMLX **`omlx/Qwen4-35B-A3B-oQ6e-mtp`** (`http://127.0.0.1:8000/v1`) pinned as `model`, `small_model`, `default_agent: "builder"`, and on `builder` / `tester` / `reviewer` (explicitly **NOT** `NemoChonk-Nano-95B-A7B-Uncensored-oQ3e-mtp`).
- No paid signups or paid cloud APIs.
- No `muse-mcp`.
- Preserve uncommitted-snapshot backup tags (`backup/studio-ui-20261227`, `backup/wip-identity-lock-20261227`) and all `*.bak-20261227-*` files.
- Do not touch or resume identity-lock work.
