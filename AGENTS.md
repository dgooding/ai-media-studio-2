# Working rules for AI coding agents

Read this before changing anything. Applies to Antigravity, OpenCode, Cursor or any other agent.

## Layout

- `backend.py` — FastAPI app, all HTTP routes. Serves `web/` and `/outputs`.
- `studio_core/` — `config.py` (paths + memory telemetry), `catalog.py` (model catalog + HF scanning),
  `omlx.py` (local Qwen 4 client, prompt enhance, VLM inspect, offload), `runner.py` (subprocess jobs, history),
  `presets.py` (prompt style presets).
- `mcp_server.py` — stdio MCP surface. **Additive changes only**: renaming or removing a tool silently breaks
  already-running MCP clients (Antigravity spawns its own child with the old code).
- `web/` — plain HTML/CSS/JS, no build step.
- `opencode.json`, `docs/CHAT_HANDOFF.md`, `CHANGELOG.md` — OpenCode config, handoff context, and beta changelog.

## Shared local services (do not break)

| Service | Owner | Notes |
| --- | --- | --- |
| `127.0.0.1:7860` | launchd `com.user.ai-media-studio` | This app. Restart: `launchctl kickstart -k gui/$UID/com.user.ai-media-studio` |
| `127.0.0.1:8000` | launchd `com.omlx.server` | Qwen 4 server, **shared with Antigravity**. Never edit `~/.omlx` or that plist casually. |

- `~/.gemini/**` belongs to Antigravity. Do not read-modify it from this repo's work.
- Only one render runs at a time (`JOB_MANAGER`). A second request returns 409 by design.
- `:8787` is not this app.

## Invariants

- Renders must stay isolated child processes (`start_new_session=True`) so idle RAM returns to 0.
- Do not raise the model context above 32k in consumer configs: 30 GB weights + large KV does not fit 64 GB.
- `studio_core/omlx.py` refuses to unload Qwen while `active_requests > 0`, even when forced.
- `offline_lock` covers render subprocesses (`HF_HUB_OFFLINE`); the explicit "Scan HF Hub" action is the only
  intended network path.
- `launchd` runs with a minimal `PATH` that excludes `/usr/sbin`; use `/usr/sbin/sysctl` (or `shutil.which("sysctl") or "/usr/sbin/sysctl"`) when shelling out to `sysctl`.

## Validation before every commit

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:7860/api/status          # expect 200
curl -s -X POST http://127.0.0.1:7860/api/enhance \
  -H 'Content-Type: application/json' -d '{"raw_prompt":"a red bicycle"}' | head -c 200
.venv/bin/python -c "import backend, studio_core.runner, studio_core.omlx"          # import smoke test
```

Full workflow check: `.venv/bin/python test_workflow.py`.

## Git

Work on `studio-ui` (`studio2` tracks `studio-ui -> main` on `ai-media-studio-2`; `origin` tracks `studio-ui` on `ai-media-studio`). Never push directly to `origin/main`. One concern per commit; include the validation output that
proves the change in the commit message body.
