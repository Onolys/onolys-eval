"""Persisted names and bounded worker execution policy."""

UPLOADS_COLLECTION = "eval_uploads"
RUNS_COLLECTION = "eval_runs"
SLOTS_COLLECTION = "eval_slots"
SESSIONS_COLLECTION = "eval_sessions"
CELLS_COLLECTION = "eval_cells"
TRANSCRIPT_PREFIX = "eval-transcripts"
GOLD_PREFIX = "gold"
REPORT_PREFIX = "eval-reports"
TERMINAL_CELL_STATES = frozenset({"done", "failed", "cancelled"})
ACTIVE_RUN_STATES = frozenset({"queued", "running"})
CELL_MAX_ATTEMPTS = 2
CELL_LEASE_S = 900
CELL_TIMEOUT_S = 840
TASK_DEADLINE_S = 900
ROUTE_SNAPSHOT_VERSION = 1
ROUTER_ALLOWED_FAILS = 5
ROUTER_COOLDOWN_S = 30
EVALUATIONS = ("miti", "oneshot-single", "oneshot-split")

TICK_LEASE_S = 120
TICK_DELAY_S = 10
STALE_TICK_S = 60
HANDLER_ERROR_LIMIT = 3
SWEEP_PAGE_SIZE = 50
DELETE_RETRY_DELAY_S = 30
DELETE_MAX_ATTEMPTS = 10
ZERO_USAGE = {"input_tokens": 0, "output_tokens": 0, "calls": 0}
