# OpenBot Crew Loop — parallel lanes, pipelined (bottleneck cleanup 2026-12-27)

Old loop (audit→Builder sole-writer→Tester→Reviewer→commit) serialized everything behind local Qwen4 and left free models read-only/idle. New loop:

1. **Assign from backlog** (`.openbot-crew/backlog.md`) in parallel by lane: DeepSeek=backend writer, Nemotron=UI writer, Builder=integrator, Tester=targeted+full, Reviewer=pre-review on arrival, Orchestrator=refill lanes, never idle-wait.
2. **Disjoint files edit concurrently** in main tree; same-file work uses worktree/patch, Builder integrates.
3. **Per-lane pipeline:** patch lands → Tester targeted tests → Reviewer APPROVED/CHANGES_REQUESTED → Builder commit+log that lane. Full suite + 1440/880 screenshots once pre-commit (screenshots only if UI touched; backend-only lane skips screenshots).
4. **Overlap cycles:** audit/backlog refill for N+1 while N is in test/review. Audits timeboxed 10 min, output ranked file:line findings to backlog.
5. **Commit locally per lane** on `openbot-crew-20261227`; push only with Daniel's explicit authorization for that push.

## Service-loss fallback (Daniel 2026-12-27)
Cap/outage/429 on any provider: queue that lane in backlog (provider, time, reset ETA), reroute per orchestrator.md fallback order (non-shared free pool → Gemini if quota → Qwen4 max 2 concurrent → queued + local test/doc work), never idle-wait, never retry-loop a capped provider. All OpenCode free models share one limit. Gemini down: DeepSeek orchestrator fallback or Builder coordinates, Reviewer queues, no self-approval. Free down: Qwen4 Builder/Tester integrate/test + top PRE-CLEARED item; after reset stagger max 2 free writers, resume queued lanes in order. Qwen4 down: patches queue, no NemoChonk substitute without Daniel. Log provider/error/time/reset/tokens in backlog + crew log.

Streamlined local mode: bail to Qwen4 = spin down to 3 active (Builder, Tester, Orchestrator/Reviewer rotating; max 2 concurrent Qwen calls), all other lanes QUEUED/paused in backlog, priority lanes only (top PRE-CLEARED, approved integration, failing tests), no new audits. Exit when free/Gemini verified back with real reply; resume staggered max 2 free writers.

## Constraints
- Builder/Tester local Qwen4 (NOT NemoChonk, concurrency 2 full); Reviewer/Orchestrator Gemini Neon High (full); DeepSeek=backend, Nemotron=UI, Security=Ember free, Docs/UX=MiMo free, Perf/Tests=Hy4 free — ALL OpenCode free models share ONE usage limit, disjoint files, stagger max 2 concurrent free writers. NVIDIA/Gemini API entries env-var keys only, Daniel enters keys on Mac.
- No paid signups/APIs, no private/personal/health/financial data or secrets to free cloud, no `muse-mcp`.
- Never touch/resume identity-lock; preserve backup tags + `*.bak-20261227-*`; 0px border-radius invariant.

## Local-mode efficiency (Daniel 2026-12-28)
Compact at ~50%/cycle-end (status+HEAD+files+tests+next only); cache-friendly stable-prefix prompts, reuse session/prefill; batch 2-3 disjoint backlog items per assignment; max 2 concurrent Qwen; targeted tests per lane, full suite once pre-commit per batch; no re-auditing DONE modules — audit untouched only.
