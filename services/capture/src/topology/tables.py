BROWSER_AUTH_TABLE = "capture_browser_auth"
BROWSER_SLOTS_TABLE = "capture_browser_slots"
DEAD_LETTERS_TABLE = "capture_dead_letters"
HOST_LIMITS_TABLE = "capture_host_limits"
FRONTIER_TABLE = "capture_frontier"
OUTBOX_TABLE = "capture_outbox"
RUNS_TABLE = "capture_runs"
SNAPSHOTS_TABLE = "capture_snapshots"

CAPTURE_TABLES = (
    FRONTIER_TABLE,
    RUNS_TABLE,
    SNAPSHOTS_TABLE,
    OUTBOX_TABLE,
    BROWSER_SLOTS_TABLE,
    DEAD_LETTERS_TABLE,
    HOST_LIMITS_TABLE,
    BROWSER_AUTH_TABLE,
)
