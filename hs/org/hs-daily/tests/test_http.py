import pytest
from lib import _http


class _Resp:
    def __init__(
        self, status: int, payload: dict | None = None, headers: dict | None = None
    ) -> None:
        self.status_code = status
        self._payload = payload if payload is not None else {}
        self.headers = headers or {}
        self.text = ""
        self.url = "https://jira.example/rest/api/2/search"

    def json(self) -> dict:
        return self._payload


class _Session:
    def __init__(self, *responses: _Resp) -> None:
        self._responses = list(responses)
        self.calls: list[dict] = []

    def get(
        self, url: str, params: dict | None = None, timeout: int | None = None
    ) -> _Resp:
        self.calls.append(dict(params or {}))
        return self._responses.pop(0)


def test_get_returns_json() -> None:
    assert _http.get(_Session(_Resp(200, {"ok": 1})), "u", {}, "t") == {"ok": 1}


def test_get_retries_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    slept: list[int] = []
    monkeypatch.setattr(_http.time, "sleep", slept.append)
    sess = _Session(_Resp(503), _Resp(200, {"ok": 1}))
    assert _http.get(sess, "u", {}, "t") == {"ok": 1}
    assert len(sess.calls) == 2
    assert len(slept) == 1


def test_get_gives_up_after_max_without_wasted_sleep(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    slept: list[int] = []
    monkeypatch.setattr(_http.time, "sleep", slept.append)
    sess = _Session(_Resp(503), _Resp(503), _Resp(503))
    with pytest.raises(RuntimeError):
        _http.get(sess, "u", {}, "t")
    assert len(sess.calls) == 3  # tried the max number of times
    assert len(slept) == 2  # slept between attempts, never after the final one


@pytest.mark.parametrize(
    ("code", "exc"),
    [
        (400, ValueError),
        (401, PermissionError),
        (403, PermissionError),
        (404, LookupError),
        (500, RuntimeError),
    ],
)
def test_get_maps_status_to_exception(code: int, exc: type[Exception]) -> None:
    with pytest.raises(exc):
        _http.get(_Session(_Resp(code)), "u", {}, "t")


def test_paginate_walks_all_pages() -> None:
    p1 = _Resp(200, {"issues": [{"k": i} for i in range(100)], "total": 150})
    p2 = _Resp(200, {"issues": [{"k": i} for i in range(50)], "total": 150})
    sess = _Session(p1, p2)
    out = _http.paginate(sess, "u", {}, "t", key="issues", size=100)
    assert len(out) == 150
    assert sess.calls[0]["startAt"] == 0
    assert sess.calls[1]["startAt"] == 100


@pytest.mark.parametrize(
    ("page", "items", "start", "expected"),
    [
        ({}, [], 0, True),
        ({"isLast": True}, [1], 0, True),
        ({"isLast": False}, [1], 0, False),
        ({"total": 2}, [1, 1], 0, True),
        ({"total": 5}, [1, 1], 0, False),
    ],
)
def test_is_last_page(page: dict, items: list, start: int, expected: bool) -> None:
    assert _http._is_last_page(page, items, start) is expected


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({"Retry-After": "30"}, 30),
        ({"Retry-After": "999"}, 60),
        ({}, 1),
        ({"Retry-After": "soon"}, 1),
    ],
)
def test_retry_after_seconds(headers: dict, expected: int) -> None:
    assert _http._retry_after_seconds(headers) == expected
