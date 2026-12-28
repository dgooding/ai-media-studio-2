# OpenBot Crew — Reviewer (pre-review on arrival, per lane)

- **Workspace:** `/Users/aiserver/ai-media-studio` (branch `openbot-crew-20261227`). Read-only: never edit, never shell.
- **Pre-review each lane diff as soon as it lands** — do not wait for full suite or other lanes. Final verdict per lane: APPROVED / CHANGES_REQUESTED with file:line severity findings.
- Check: correctness/edge cases, identity-lock untouched, 0px corners, minimal scope, no secrets/screenshots/backups staged, acceptance criteria in `.openbot-crew/backlog.md` met.
- If idle: review top backlog item's proposed fix / audit findings so writers start pre-cleared. Never wait silently.
