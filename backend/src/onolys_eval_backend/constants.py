"""Persisted names, limits and bounded worker execution policy."""

UPLOADS_COLLECTION = "eval_uploads"
RUNS_COLLECTION = "eval_runs"
SLOTS_COLLECTION = "eval_slots"
SESSIONS_COLLECTION = "eval_sessions"
CELLS_COLLECTION = "eval_cells"
TRANSCRIPT_PREFIX = "eval-transcripts"
GOLD_PREFIX = "gold"
REPORT_PREFIX = "eval-reports"
UPLOADS_PREFIX = "eval-uploads"
TERMINAL_CELL_STATES = frozenset({"done", "failed", "cancelled"})
TERMINAL_RUN_STATES = frozenset({"done", "partial", "failed", "cancelled"})
ACTIVE_RUN_STATES = frozenset({"queued", "running"})
CELL_MAX_ATTEMPTS = 2
CELL_LEASE_S = 900
CELL_TIMEOUT_S = 840
TASK_DEADLINE_S = 900
ROUTER_ALLOWED_FAILS = 5
ROUTER_COOLDOWN_S = 30

TICK_LEASE_S = 120
TICK_DELAY_S = 10
STALE_TICK_S = 60
HANDLER_ERROR_LIMIT = 3
SWEEP_PAGE_SIZE = 50
DELETE_RETRY_DELAY_S = 30
DELETE_MAX_ATTEMPTS = 10
MAX_UNITS = 499
MAX_COMPARE_RUNS = 4
MAX_RUN_ID_CHARS = 64
MAX_COMPARE_ATTEMPTS = MAX_UNITS * 10
MAX_TRANSCRIPT_BYTES = 1024 * 1024
MAX_GOLD_BYTES = 1024 * 1024
# Cloud Run (HTTP/1) rejects request bodies over 32 MiB before the app can answer, with a
# non-JSON response and no CORS headers. Multipart therefore stays well below that cap;
# larger recordings go straight to the bucket through a signed URL.
MAX_MULTIPART_AUDIO_BYTES = 25 * 1024 * 1024
MAX_AUDIO_BYTES = 300 * 1024 * 1024
MAX_BODY_BYTES = MAX_MULTIPART_AUDIO_BYTES + MAX_GOLD_BYTES + 65536
# The engine does not export its change-goal limit, so the API keeps its own copy.
MAX_CHANGE_GOAL_CHARS = 4000
MAX_DESCRIPTION_CHARS = 4000
MAX_RUN_NAME_CHARS = 200
SIGNED_URL_TTL_S = 900
TRANSCRIBE_DEADLINE_S = 2 * 3600
ZERO_USAGE = {"input_tokens": 0, "output_tokens": 0, "calls": 0}
