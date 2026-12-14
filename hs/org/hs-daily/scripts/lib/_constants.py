from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent.parent
ASSETS_DIR = SKILL_ROOT / "assets"
CONFIG_DIR = ASSETS_DIR / "config"
CRITICAL_CONFIG_PATH = CONFIG_DIR / "critical.json"

JIRA_BASE_URL = "https://jira2.workday.com"
DEFAULT_SLACK_WORKSPACE = "hiredscore.slack.com"

SCHEMA_VERSION = 1

DEFAULT_LOOKBACK_DAYS = 1
MAX_LOOKBACK_DAYS = 14
WEEKEND_ROLLBACK_DAYS = 3
DEFAULT_SLACK_TOP_N = 8
MAX_SLACK_TOP_N = 50

HOURS_DIGITS = 2
SCORE_DIGITS = 3

DONE_CATEGORY = "done"
IN_PROGRESS_CATEGORY = "indeterminate"
TODO_CATEGORY = "new"

BLOCKER_STATUS_TOKENS = ("block", "wait", "hold", "impedi", "stuck")
BLOCKER_LABEL_TOKENS = ("blocked", "blocker", "impediment", "waiting")

# Applied by the test harness (conftest) for a hermetic locale/timezone. Runtime
# determinism does not rely on these: outputs are ordered explicitly (sorted /
# json sort_keys) and every timestamp uses datetime.now(UTC). (PYTHONHASHSEED is
# intentionally omitted — Python reads it only at interpreter start, so setting it
# here is a no-op, and hash order never affects the output anyway.)
DET_ENV = {
    "LC_ALL": "C",
    "LANG": "C",
    "TZ": "UTC",
}
