import os
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, timedelta

import requests
from lib._constants import JIRA_BASE_URL
from lib._http import (
    PAGE_SIZE_ISSUES as _PAGE_SIZE_ISSUES,
    get as _get,
    make_session as make_session,
    paginate as _paginate,
)

TOKEN_ENV_VARS: tuple[str, ...] = ("MCP_JIRA_TOKEN", "JIRA_TOKEN", "JIRA_PAT")
_TODAY_FALLBACK_DAYS = 14
_WORKED_FIELDS = "summary,status,issuetype,assignee,updated,labels,worklog"
_TODAY_FIELDS = "summary,status,issuetype,assignee,updated,labels"

FETCH_ERRORS: tuple[type[BaseException], ...] = (
    ValueError,
    PermissionError,
    LookupError,
    RuntimeError,
    requests.RequestException,
    KeyError,
)


@dataclass(frozen=True)
class FetchConfig:
    base_url: str = JIRA_BASE_URL


def jira_url(base: str, key: str) -> str:
    return f"{base.rstrip('/')}/browse/{key}"


def resolve_token() -> str:
    for name in TOKEN_ENV_VARS:
        if value := os.environ.get(name):
            return value
    raise ValueError(
        "No Jira token found. Set one of MCP_JIRA_TOKEN, JIRA_TOKEN, or JIRA_PAT to a "
        "Workday-Jira Bearer PAT (jira2.workday.com -> My Account -> Personal Access "
        "Tokens)."
    )


def log_failure(label: str, exc: BaseException) -> None:
    print(f"{label}: {exc.__class__.__name__}: {exc}", file=sys.stderr)


def fetch_myself(sess: requests.Session, cfg: FetchConfig, token: str) -> dict:
    return _get(sess, f"{cfg.base_url}/rest/api/2/myself", {}, token)


def search_users(
    sess: requests.Session, cfg: FetchConfig, query: str, token: str
) -> list[dict]:
    url = f"{cfg.base_url}/rest/api/2/user/search"
    return _get(sess, url, {"username": query, "maxResults": 10}, token) or []


def _match_sort_key(user: dict) -> tuple[str, str, str]:
    return (
        str(user.get("name") or ""),
        str(user.get("key") or ""),
        str(user.get("emailAddress") or ""),
    )


def resolve_subject_raw(
    sess: requests.Session, cfg: FetchConfig, token: str, user_query: str | None
) -> dict:
    if not user_query:
        return fetch_myself(sess, cfg, token)
    # Sort so a non-exact match resolves to a stable user regardless of the order
    # /user/search returns.
    matches = sorted(search_users(sess, cfg, user_query, token), key=_match_sort_key)
    if not matches:
        raise LookupError(f"no Jira user matches {user_query!r}")
    wanted = user_query.strip().lower()
    exact = [
        u
        for u in matches
        if wanted in {str(u.get(k) or "").lower() for k in ("name", "emailAddress")}
    ]
    return (exact or matches)[0]


def _esc(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"')


def _author_expr(name: str | None) -> str:
    # Jira's currentUser() lets the token-owner searches run without waiting on the
    # identity lookup; an explicit --user/--email resolves to a quoted name.
    return f'"{_esc(name)}"' if name else "currentUser()"


def worklog_jql(author: str, window: dict) -> str:
    return (
        f"worklogAuthor = {author} "
        f'AND worklogDate >= "{window["start_date"]}" '
        f'AND worklogDate <= "{window["end_date"]}"'
    )


def status_changed_jql(author: str, window: dict) -> str:
    return (
        f"status CHANGED BY {author} "
        f'DURING ("{window["start_date"]}", "{window["snapshot_date"]}")'
    )


def today_sprint_jql(author: str) -> str:
    return f"assignee = {author} AND sprint IN openSprints() AND statusCategory != Done"


def today_recent_jql(author: str, snapshot_date: str) -> str:
    recent = (
        date.fromisoformat(snapshot_date) - timedelta(days=_TODAY_FALLBACK_DAYS)
    ).isoformat()
    return f'assignee = {author} AND statusCategory != Done AND updated >= "{recent}"'


def _search(
    sess: requests.Session,
    cfg: FetchConfig,
    jql: str,
    token: str,
    *,
    fields: str,
    expand: str | None = None,
) -> list[dict]:
    url = f"{cfg.base_url}/rest/api/2/search"
    params: dict = {"jql": jql, "fields": fields}
    if expand:
        params["expand"] = expand
    return _paginate(sess, url, params, token, key="issues", size=_PAGE_SIZE_ISSUES)


def _safe_search(
    sess: requests.Session,
    cfg: FetchConfig,
    label: str,
    jql: str,
    token: str,
    *,
    fields: str,
    expand: str | None = None,
) -> list[dict]:
    try:
        return _search(sess, cfg, jql, token, fields=fields, expand=expand)
    except FETCH_ERRORS as exc:
        log_failure(f"{label} jql={jql!r}", exc)
        return []


def _status(raw: dict | None) -> dict:
    safe = raw or {}
    cat = safe.get("statusCategory") or {}
    return {
        "name": str(safe.get("name") or ""),
        "category": str(cat.get("key") or "undefined"),
    }


def _person(raw: dict | None) -> dict:
    safe = raw if isinstance(raw, dict) else {}
    return {
        "name": str(safe.get("name") or ""),
        "key": str(safe.get("key") or ""),
        "displayName": str(safe.get("displayName") or ""),
        "emailAddress": str(safe.get("emailAddress") or ""),
    }


def _assignee(fields: dict) -> dict:
    return _person(fields.get("assignee"))


def _worklog(fields: dict) -> list[dict]:
    entries = ((fields.get("worklog") or {}).get("worklogs")) or []
    return [
        {
            "author": _person(w.get("author")),
            "started": str(w.get("started") or ""),
            "seconds": int(w.get("timeSpentSeconds") or 0),
        }
        for w in entries
    ]


def _changelog(raw: dict) -> list[dict]:
    histories = ((raw.get("changelog") or {}).get("histories")) or []
    return [
        {
            "author": _person(h.get("author")),
            "created": str(h.get("created") or ""),
            "items": [
                {
                    "field": str(it.get("field") or ""),
                    "from_string": str(it.get("fromString") or ""),
                    "to_string": str(it.get("toString") or ""),
                }
                for it in (h.get("items") or [])
            ],
        }
        for h in histories
    ]


def _base_issue(raw: dict, base_url: str) -> tuple[dict, dict]:
    fields = raw.get("fields") or {}
    key = str(raw.get("key") or "")
    return fields, {
        "key": key,
        "url": jira_url(base_url, key),
        "summary": str(fields.get("summary") or ""),
        "issue_type": str((fields.get("issuetype") or {}).get("name") or ""),
        "status": _status(fields.get("status")),
        "assignee": _assignee(fields),
        "labels": list(fields.get("labels") or []),
        "updated": str(fields.get("updated") or ""),
    }


def _warn_if_worklog_truncated(key: str, worklog: dict) -> None:
    # /search embeds only the first ~20 worklogs; warn (rather than fetch more)
    # when there are more, so an under-counted hours figure isn't silent.
    total = int(worklog.get("total") or 0)
    shown = len(worklog.get("worklogs") or [])
    if total > shown:
        print(
            f"warning: {key} shows {shown}/{total} worklogs (Jira inline cap); "
            "logged hours may be understated",
            file=sys.stderr,
        )


def normalize_worked_issue(raw: dict, base_url: str) -> dict:
    fields, base = _base_issue(raw, base_url)
    _warn_if_worklog_truncated(base["key"], fields.get("worklog") or {})
    return {**base, "worklog": _worklog(fields), "changelog": _changelog(raw)}


def normalize_today_issue(raw: dict, base_url: str, *, in_active_sprint: bool) -> dict:
    _fields, base = _base_issue(raw, base_url)
    return {**base, "in_active_sprint": in_active_sprint}


def _dedupe_by_key(issues: list[dict]) -> list[dict]:
    by_key: dict[str, dict] = {}
    for issue in issues:
        by_key.setdefault(issue["key"], issue)
    return sorted(by_key.values(), key=lambda i: i["key"])


@dataclass(frozen=True)
class _SearchSpec:
    label: str
    jql: str
    fields: str
    expand: str | None = None


def _run_searches(
    sess: requests.Session, cfg: FetchConfig, token: str, specs: list[_SearchSpec]
) -> list[list[dict]]:
    # The searches are independent Jira round-trips and latency dominates, so run
    # them concurrently. Output preserves input order, keeping merges deterministic.
    def run(spec: _SearchSpec) -> list[dict]:
        return _safe_search(
            sess,
            cfg,
            spec.label,
            spec.jql,
            token,
            fields=spec.fields,
            expand=spec.expand,
        )

    with ThreadPoolExecutor(max_workers=len(specs)) as pool:
        return list(pool.map(run, specs))


def _today_from_raw(
    sprint_raw: list[dict], recent_raw: list[dict], base_url: str
) -> list[dict]:
    # The recent-updated query is only a fallback for teams without sprints. When
    # the active sprint has issues, use only those; otherwise "today" fills with
    # every recently-touched open ticket, which is not a plan.
    chosen, in_sprint = (sprint_raw, True) if sprint_raw else (recent_raw, False)
    return _dedupe_by_key(
        [
            normalize_today_issue(it, base_url, in_active_sprint=in_sprint)
            for it in chosen
        ]
    )


def _search_specs(author: str, window: dict) -> list[_SearchSpec]:
    return [
        _SearchSpec(
            "worklog", worklog_jql(author, window), _WORKED_FIELDS, "changelog"
        ),
        _SearchSpec(
            "status-changed",
            status_changed_jql(author, window),
            _WORKED_FIELDS,
            "changelog",
        ),
        _SearchSpec("today-sprint", today_sprint_jql(author), _TODAY_FIELDS),
        _SearchSpec(
            "today-recent",
            today_recent_jql(author, window["snapshot_date"]),
            _TODAY_FIELDS,
        ),
    ]


def _assemble(
    results: list[list[dict]], base_url: str
) -> tuple[list[dict], list[dict]]:
    worklog_raw, status_raw, sprint_raw, recent_raw = results
    worked = _dedupe_by_key(
        [normalize_worked_issue(it, base_url) for it in worklog_raw + status_raw]
    )
    return worked, _today_from_raw(sprint_raw, recent_raw, base_url)


def fetch_all(
    sess: requests.Session,
    cfg: FetchConfig,
    token: str,
    user_query: str | None,
    window: dict,
) -> tuple[dict, list[dict], list[dict]]:
    if user_query:
        # An explicit user must be resolved before searching by name.
        subject_raw = resolve_subject_raw(sess, cfg, token, user_query)
        author = _author_expr(subject_raw.get("name") or subject_raw.get("key"))
        results = _run_searches(sess, cfg, token, _search_specs(author, window))
        return subject_raw, *_assemble(results, cfg.base_url)
    # Token owner: the identity lookup and the searches are independent, so run
    # them together (searches use currentUser()) to keep /myself off the path.
    specs = _search_specs("currentUser()", window)
    with ThreadPoolExecutor(max_workers=1 + len(specs)) as pool:
        subject_fut = pool.submit(fetch_myself, sess, cfg, token)
        search_futs = [
            pool.submit(
                _safe_search,
                sess,
                cfg,
                s.label,
                s.jql,
                token,
                fields=s.fields,
                expand=s.expand,
            )
            for s in specs
        ]
        subject_raw = subject_fut.result()
        results = [fut.result() for fut in search_futs]
    return subject_raw, *_assemble(results, cfg.base_url)
