#!/bin/bash
cd /Users/aiserver/ai-media-studio || exit 1
python3 -m json.tool opencode.json > /dev/null && echo JSON_OK
nohup opencode run --agent security "Security lane task 1 from .openbot-crew/backlog.md: audit backend.py and studio_core/ for path traversal/containment, secrets in responses/logs, upload validation. Write tests/test_security_*.py only, ranked file:line findings in your report. No backend/web edits, never identity-lock, never push. End report with SECURITY_DONE." > /tmp/bot-security.log 2>&1 &
echo security_pid=$!
nohup opencode run --agent docs-ux "Docs/UX lane task 1 from .openbot-crew/backlog.md: audit docs/ and README vs current behavior after Cycles 003-007, fix stale docs in docs/** only, propose exact UX copy changes for Nemotron in your report. No web/app.js edits, never identity-lock, never push. End report with DOCSUX_DONE." > /tmp/bot-docsux.log 2>&1 &
echo docsux_pid=$!
nohup opencode run --agent perf-tests "Perf/Tests lane task 1 from .openbot-crew/backlog.md: find repeatable hot paths and coverage gaps for DONE backlog items, add tests/test_perf_*.py or bench script under .openbot-crew/bench_*.py only, measurements in report. No backend/web edits, never identity-lock, never push. End report with PERF_DONE." > /tmp/bot-perf.log 2>&1 &
echo perf_pid=$!
sleep 2
ps aux | grep -E 'opencode run --agent (security|docs-ux|perf-tests)' | grep -v grep | awk '{print $2, $11, $12, $13, $14}'
