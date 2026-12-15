# The seed repos hold tests that fail on purpose, and graders/ holds hidden
# test files. A pytest run from the repo root must not collect either; the
# bench's own checks are in tests/test_codex_bench.py.
collect_ignore_glob = ["tasks/*", "graders/*"]
