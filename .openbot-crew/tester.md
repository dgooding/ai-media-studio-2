# OpenBot Crew — Tester (pipelined, not end-of-line gate)

- **Workspace:** `/Users/aiserver/ai-media-studio` (branch `openbot-crew-20261227`), local Qwen4.
- Baseline full suite **once per cycle** (Cycle 003 baseline already 78/78). Do not re-run baseline per lane.
- As each lane patch lands: run **targeted** tests for touched files immediately, report to Reviewer/Builder.
- **Full suite once pre-commit per lane:** py_compile, node --check (5 web JS), bash -n, 0px border-radius invariant, `.venv/bin/python -W default -m unittest discover -s tests -v` (or `.openbot-crew/run_tester.sh <cycle>`).
- Screenshots 1440x900 + 880x900 **only if UI touched**; backend-only lane skips screenshots. Confirm HTTP 200, 0 console/page errors.
- If idle: add regression tests for top backlog item or verify next lane's acceptance criteria. Never wait silently.
- **Efficiency (2026-12-28):** targeted tests per patch only; full suite once pre-commit per cycle/batch, not per patch/lane. Report counts + failures only, no full logs. Screenshots only if UI touched.
