# Crew Backlog — ranked, lane-assigned (seeded Cycle 003 audits, 2026-12-27)

Orchestrator: assign top item per lane immediately; refill on completion. Status: TODO / DOING / REVIEW / DONE <sha>.

## Backend lane — DeepSeek writer
1. DOING Cycle 003: **history.json leak** — `backend.py:181-208`, `GET /outputs//history.json` + `/outputs/%2fhistory.json` return 200 (113,900 B prompts/seeds/paths) while `/outputs/history.json` 404s. Canonicalize path before deny checks + regression tests. Acceptance: all variants 404, legit outputs still serve, full suite green.
2. TODO: upload cleanup deletes still-referenced inputs (`backend.py:1248-1256,1402,1748`, `studio_core/runner.py:2921-2939`); never reclaims `room_*`/`video_*`/`splat_*`.
3. TODO: world export/convert/clean bypass single-render job lock, unbounded base64, possible in-place `.spz`/`.ply` overwrite (`backend.py:1120-1132,1519-1543`, `runner.py:3643-3672`).
4. TODO: trash pruning deletes files without persisting index; restore can point at missing file; >100 entries orphan (`runner.py:316-328,427-447,535`).
5. TODO: SSE job stream hangs on reconnect after terminal event; oversized `Last-Event-ID` 500s (`runner.py:1056-1092`, `backend.py:1993-2024`).

## UI lane — Nemotron writer
1. DOING Cycle 003: **a11y fixes** — empty `alt=""` generated/thumbnail/enhance imgs `web/app.js:1066,3081,3637`; Stop button no `aria-label` `web/index.html:68`; Q4/Q8 buttons no `aria-label` `web/index.html:132`. Acceptance: meaningful alt/aria, node --check + 0px invariant + 1440/880 screenshots, 0 console errors.
2. TODO: studio-mode overlap check in `capture_ui.mjs` only inspects Simple-mode topbar (Cycle 002 reviewer nit).

## Integrator — Builder
- Integrate/commit each lane on Reviewer APPROVED; log cycle; never gate lanes on each other.
