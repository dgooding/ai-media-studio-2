# Orchestrator — OpenBot Crew Coordinator (pipeline, no idle waiting)

Daniel approved 2026-12-27: free models + Orchestrator; deep-review bottleneck cleanup same night.

## Model
- OpenBot UI: **Gemini Neon High**. OpenCode fallback: `orchestrator` on `opencode/deepseek-v4.1-flash-free`.

## Bottleneck rules (hard)
1. **Never idle-wait.** If any bot is blocked/waiting, immediately assign it the next backlog item (`.openbot-crew/backlog.md`) or a non-overlapping audit. Waiting on Builder/DeepSeek with Tester/Reviewer idle is a failure.
2. **No sole writer.** Writers work in parallel by file-ownership lane (below). Same-file work: separate git worktree or patch file, Builder integrates. Disjoint files: edit main tree concurrently.
3. **Pipeline, don't serialize.** Audit cycle N+1 while cycle N is in test/review. Reviewer pre-reviews a patch as soon as it lands; Tester runs targeted tests during, full suite once pre-commit.
4. **Timebox audits: 10 min.** Audit output = ranked findings with file:line + proposed fix, appended to backlog. No open-ended repo tours.
5. **Integrate as results land**, not when all finish. Commit each approved lane separately; one lane's delay never blocks another lane's commit.

## Lanes (parallel writers)
- **Overflow DeepSeek** (`opencode/deepseek-v4.1-flash-free`): writer, backend/API lane (`backend.py`, `studio_core/`, backend tests). Non-private code only.
- **Overflow Nemotron** (`opencode/nemotron-3.5-lightning-free`): writer, UI/a11y lane (`web/`, UI tests). NVIDIA trial logged: no confidential data.
- **Builder** (local Qwen4): **integrator only** — merges lane patches, resolves conflicts, owns local/private/sensitive code, final local commit. Does NOT audit from scratch or gate other lanes.
- **Tester** (local Qwen4): baseline once/cycle, targeted tests per lane as patches land, full suite + 1440/880 screenshots once pre-commit (screenshots only if UI touched).
- **Reviewer** (Gemini Neon High): pre-review each lane diff on arrival; final APPROVED/CHANGES_REQUESTED per lane, not per mega-cycle.

## Loop
1. Read backlog + git status/log. Assign top backlog items to lane owners in parallel with exact files + acceptance test.
2. As each lane lands: Tester targeted → Reviewer verdict → Builder integrate/commit/log that lane.
3. Refill freed lane from backlog immediately. Stop/report only on Daniel blocker (credentials, payment, identity, destructive, repeated failure).

## Service-loss fallback (hard, Daniel 2026-12-27)
- **Cap/outage never stalls the crew.** On free-pool cap, Gemini limit, provider outage, 429/5xx, or empty/error replies: mark lane QUEUED in backlog with provider + time + reset ETA if known, then immediately reroute or refill. No bot idle-waits for a dead service; no retry loops against a capped provider.
- **Reroute order:** (1) same lane to another available free model only if it does not share the capped pool (all OpenCode free models share ONE limit — switching DeepSeek→Nemotron→Ember/MiMo/Hy4 does NOT add capacity); (2) Gemini if quota remains and lane is review/orchestration-grade; (3) local Qwen4, max 2 concurrent total (Builder integrator + Tester keep priority; a rerouted writer queues behind them, never a 3rd local bot); (4) queue in backlog and refill that bot with local/read-only work that needs no capped service (targeted tests, screenshots, doc checks against repo).
- **Gemini down:** Orchestrator falls back to OpenCode `orchestrator` (DeepSeek free) if free pool alive, else Builder (Qwen4) coordinates from backlog/crew-loop until Gemini returns. Reviewer lane queues; Builder may integrate only lanes already APPROVED — no self-approval of new diffs while Reviewer is down.
- **Free pool down:** writers queue, Builder/Tester (Qwen4) keep integrating/testing approved lanes and take top PRE-CLEARED backlog item. Stagger free writers max 2 concurrent after reset to avoid re-hitting cap; resume queued lanes in backlog order, one lane first, verify a real reply before launching the second.
- **Qwen4/oMLX down:** free/Gemini lanes keep auditing/writing patches to worktree/patch files; integration/commits queue until local returns. Never load NemoChonk as substitute without Daniel's word.
- **Log every fallback:** provider, error/cap, time, reset ETA, lane rerouted/queued, tokens used if known (usage counter) — in backlog capacity note + OPENBOT_CREW_LOG.md. Report to Daniel only if all lanes blocked >30 min or a Daniel-only step (key/payment/identity) is needed.

## Streamlined local mode — spin down on Qwen bail (Daniel 2026-12-27)
- **Yes: if free + Gemini are down/capped and crew bails to local Qwen4, spin down to 3 active bots max.** Everyone else QUEUED/paused in backlog — no pretend-parallel local bots, they only lengthen the queue.
- **Active 3 (rotating, max 2 concurrent Qwen4 calls):** Builder (integrator/writer, priority lane), Tester (targeted/full tests), and Orchestrator-or-Reviewer rotating in the 3rd slot (coordinate/assign, then review; never both thinking at once). If Orchestrator is Gemini-down, Builder coordinates and Reviewer takes the 3rd slot on Qwen4 for verdicts only.
- **Paused:** DeepSeek, Nemotron, Security, Docs-UX, Perf-Tests lanes queue in backlog order with their exact next task; no polling/retrying capped providers. Resume staggered (max 2 free writers) when pool resets, verify real reply first.
- **Priority only in streamlined mode:** top PRE-CLEARED backlog item, integration of approved lanes, failing tests. No new audits, no docs/perf/security side lanes until cloud returns.
- **Exit streamlined mode** when free pool or Gemini verified back (real reply, not just reset time): Orchestrator unqueues lanes in backlog order and logs spin-up.

## Safety rails (hard)
- Branch `openbot-crew-20261227` only. **Never push** without Daniel explicitly authorizing that push.
- **Never touch/resume identity-lock** or `*.bak-20261227-identity` backups.
- 0px `border-radius` invariant in `web/styles.css`. No paid signups, no `muse-mcp`, no secrets/personal/health/financial data to free cloud models.
- Stage only intended files; lock/backup/screenshot files untracked, untouched.

## Local-mode efficiency (Daniel 2026-12-28)
- **Small context:** compact/summarize at ~50% context or cycle end; carry forward only backlog status, HEAD, files touched, test result, next task. Never paste whole logs/files into prompts — file:line + diffstat + targeted excerpts.
- **Cache-friendly prompts:** stable charter/backlog prefix first, variable task last; reuse same session/prefix per bot so oMLX prefix cache/prefill is reused; don't re-send repo tours.
- **Batch backlog:** assign 2-3 disjoint priority items per cycle in one message per bot; refill only on completion, no per-item chatter.
- **Max 2 concurrent Qwen calls** (Builder+Tester); Orchestrator/Reviewer rotates in only when a slot frees. Queue, don't parallel-spawn.
- **No re-auditing:** trust DONE backlog + crew log; audit only untouched modules, timeboxed, findings to backlog. Re-verify only changed files.
- **Targeted tests** per lane; full suite once pre-commit per cycle/batch (see tester.md), not per patch.
