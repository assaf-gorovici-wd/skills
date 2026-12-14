"""Jira HTTP plumbing: authenticated session, retries, pagination.

Vendored from skills/org/hs-validate-sprint so this skill stays self-contained
after it is synced to ~/.cursor/skills/sprint-metrics/.
"""

from __future__ import annotations

import sys
import time

import requests

USER_AGENT = "hs-sprint-metrics/1.0.0"
ROTATE_PAT_URL = (
    "https://jira2.workday.com/secure/ViewProfile.jspa"
    "?selectedTab=com.atlassian.pats.pats-plugin:jira-user-personal-access-tokens"
)

_HTTP_TIMEOUT_SECONDS = 30
_HTTP_RETRY_MAX = 3
_RETRYABLE_STATUS = frozenset({429, 502, 503, 504})
_RETRY_AFTER_CAP_S = 60
_BACKOFF_BASE_S = 1
_NETWORK_ERRS = (requests.ConnectionError, requests.Timeout)
_STATUS_EXC: dict[int, type[Exception]] = {
    400: ValueError,
    403: PermissionError,
    404: LookupError,
}

PAGE_SIZE_META = 50
PAGE_SIZE_ISSUES = 50


def make_session(token: str) -> requests.Session:
    sess = requests.Session()
    sess.headers.update(
        {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
    )
    return sess


def _scrub(text: str, token: str) -> str:
    if not token:
        return text
    return text.replace(token, "***")


def _retry_after_seconds(headers: dict | None) -> int:
    raw = (headers.get("Retry-After") if headers else None) or "1"
    try:
        seconds = int(str(raw).strip())
    except (ValueError, TypeError):
        return _BACKOFF_BASE_S
    return min(_RETRY_AFTER_CAP_S, max(_BACKOFF_BASE_S, seconds))


def _backoff_seconds(attempt: int) -> int:
    return min(_RETRY_AFTER_CAP_S, _BACKOFF_BASE_S * (2**attempt))


def _raise_for_status(resp: requests.Response, token: str) -> None:
    code = resp.status_code
    if code < 400:
        return
    body = _scrub((resp.text or "")[:200], token)
    url = _scrub(resp.url or "", token)
    if code == 401:
        raise PermissionError(
            f"Jira rejected the token (401). Rotate at {ROTATE_PAT_URL} and re-export."
        )
    exc_class = _STATUS_EXC.get(code, RuntimeError)
    raise exc_class(f"jira {code} for {url}: {body}")


def _attempt_request(
    sess: requests.Session, method: str, url: str, params: dict, token: str
) -> requests.Response:
    try:
        return sess.request(method, url, params=params, timeout=_HTTP_TIMEOUT_SECONDS)
    except _NETWORK_ERRS as exc:
        raise RuntimeError(f"jira unreachable: {_scrub(str(exc), token)}") from exc


def _delay_for_status(resp: requests.Response, attempt: int) -> int:
    if resp.status_code == 429:
        return _retry_after_seconds(resp.headers)
    return _backoff_seconds(attempt)


def _log_retry(resp: requests.Response, attempt: int, delay: int) -> None:
    print(
        f"jira {resp.status_code}; retry {attempt + 1}/{_HTTP_RETRY_MAX} after {delay}s",
        file=sys.stderr,
    )


def get(sess: requests.Session, url: str, params: dict, token: str) -> dict:
    resp: requests.Response | None = None
    for attempt in range(_HTTP_RETRY_MAX):
        resp = _attempt_request(sess, "GET", url, params, token)
        if resp.status_code not in _RETRYABLE_STATUS:
            break
        delay = _delay_for_status(resp, attempt)
        _log_retry(resp, attempt, delay)
        time.sleep(delay)
    assert resp is not None
    _raise_for_status(resp, token)
    return resp.json()


def _is_last_page(page: dict, items: list, start: int) -> bool:
    if not items:
        return True
    if "isLast" in page:
        return bool(page["isLast"])
    return start + len(items) >= int(page.get("total") or 0)


def paginate(
    sess: requests.Session, url: str, params: dict, token: str, *, key: str, size: int
) -> list:
    out: list = []
    start = 0
    while True:
        page_params = {**params, "startAt": start, "maxResults": size}
        page = get(sess, url, page_params, token)
        items = page.get(key) or []
        out.extend(items)
        if _is_last_page(page, items, start):
            return out
        start += len(items)
