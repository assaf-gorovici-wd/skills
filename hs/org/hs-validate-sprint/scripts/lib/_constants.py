from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent.parent
ASSETS_DIR = SKILL_ROOT / "assets"

JIRA_BASE_URL = "https://jira2.workday.com"

MODE_ALL_TEAMS = "all-teams"
MODE_GROUP = "group"
MODE_TEAM = "team"
MODE_TEAMS = "teams"
MODE_BOARD_ID = "board-id"
TEAM_MODES = frozenset({MODE_TEAM, MODE_TEAMS})
JIRA_KEY_PROJECT = r"[A-Z][A-Z0-9]+"
JIRA_KEY_NUMBER = r"\d+"

DEFAULT_INVESTMENT_TYPE = "Investment"
DEFAULT_NEW_FEATURE_TYPE = "New Feature"
DEFAULT_PARENT_LINK_FIELD = "customfield_13300"
DEFAULT_EPIC_LINK_FIELD = "customfield_10006"
DEFAULT_PROJECT_KEY = "HSDEV"
DEFAULT_PREVIOUS_SPRINTS = 3
MAX_PREVIOUS_SPRINTS = 12
DEFAULT_MAX_TEAMS = 50
CAPACITY_HOURS_THRESHOLD = 55

SYNTHETIC_ASSIGNEE_USERNAMES = frozenset({"svc-hs-defassignee"})

# Case-sensitive marker on an Investment/initiative summary meaning
# "Do Not Use" — nothing should be reported against it.
DNU_MARKER = "DNU"

BUCKETS = (
    "compliant",
    "orphan",
    "missing_parent",
    "missing_contained",
    "dnu_initiative",
)
DEFICIENCY_BUCKETS = ("orphan", "missing_parent", "missing_contained", "dnu_initiative")

SCHEMA_VERSION = 1

DET_ENV = {
    "LC_ALL": "C",
    "LANG": "C",
    "TZ": "UTC",
    "PYTHONHASHSEED": "0",
}
