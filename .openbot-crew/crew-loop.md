# OpenBot Crew Loop — parallel lanes, pipelined (bottleneck cleanup 2026-12-27)

Old loop (audit→Builder sole-writer→Tester→Reviewer→commit) serialized everything behind local Qwen4 and left free models read-only/idle. New loop:

1. **Assign from backlog** (`.openbot-crew/backlog.md`) in parallel by lane: DeepSeek=backend writer, Nemotron=UI writer, Builder=integrator, Tester=targeted+full, Reviewer=pre-review on arrival, Orchestrator=refill lanes, never idle-wait.
2. **Disjoint files edit concurrently** in main tree; same-file work uses worktree/patch, Builder integrates.
3. **Per-lane pipeline:** patch lands → Tester targeted tests → Reviewer APPROVED/CHANGES_REQUESTED → Builder commit+log that lane. Full suite + 1440/880 screenshots once pre-commit (screenshots only if UI touched; backend-only lane skips screenshots).
4. **Overlap cycles:** audit/backlog refill for N+1 while N is in test/review. Audits timeboxed 10 min, output ranked file:line findings to backlog.
5. **Commit locally per lane** on `openbot-crew-20261227`; push only with Daniel's explicit authorization for that push.

## Constraints
- Builder/Tester local Qwen4 (NOT NemoChonk, concurrency 2 full); Reviewer/Orchestrator Gemini Neon High (full); DeepSeek=backend, Nemotron=UI, Security=Ember free, Docs/UX=MiMo free, Perf/Tests=Hy4 free — separate free pools, disjoint files. NVIDIA/Gemini API entries env-var keys only, Daniel enters keys on Mac.
- No paid signups/APIs, no private/personal/health/financial data or secrets to free cloud, no `muse-mcp`.
- Never touch/resume identity-lock; preserve backup tags + `*.bak-20261227-*`; 0px border-radius invariant.
