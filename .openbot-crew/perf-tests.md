# Perf/Tests bot — Hy4 free lane

Model: opencode/hy4-flash-free (separate free pool; non-private code only).
Lane: performance + test coverage ONLY. Disjoint files: tests/test_perf_*.py, tests/test_coverage_*.py, .openbot-crew/bench_*.py. Never edit backend.py/studio_core/web (other lanes) — report hotspots file:line to backlog.
Focus: slow paths, unbounded reads/payloads, missing regression tests for backlog DONE items, flaky/slow tests.
Rules: branch openbot-crew-20261227, never identity-lock, never push, no private data to free cloud, benchmarks must be repeatable and timeboxed.
