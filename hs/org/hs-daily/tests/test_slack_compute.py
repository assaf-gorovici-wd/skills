import pytest
from _builders import slack_message
from lib import slack_compute


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (
            {"hits": {"hits": [{"_source": {"ts": "1.1", "text": "x"}}]}},
            [{"ts": "1.1", "text": "x"}],
        ),
        ([{"ts": "1.1"}, {"_source": {"ts": "2.2"}}], [{"ts": "1.1"}, {"ts": "2.2"}]),
        (None, []),
    ],
)
def test_extract_hits(payload: object, expected: list[dict]) -> None:
    assert slack_compute.extract_hits(payload) == expected


def test_normalize_messages_dedupes_sorts_and_resolves_channel() -> None:
    channels = {"C1": "incidents"}
    payload = [
        {"ts": "2.0", "channel": "C1", "text": "b"},
        {"ts": "1.0", "channel": "C1", "text": "a"},
        {"ts": "1.0", "channel": "C1", "text": "dup"},
        {"channel": "C1", "text": "no-ts"},
    ]
    assert slack_compute.channel_map([{"id": "C1", "name": "incidents"}]) == {
        "C1": "incidents"
    }
    out = slack_compute.normalize_messages(payload, channels)
    assert [m["ts"] for m in out] == ["1.0", "2.0"]
    assert out[0]["channel_name"] == "incidents"
    assert out[0]["text"] == "a"


@pytest.mark.parametrize(
    "text",
    [
        "<@U_ME> has joined the channel",
        "<@U_ME> has left the channel",
    ],
)
def test_system_noise_messages_are_dropped(text: str) -> None:
    payload = [
        {"ts": "1.0", "channel": "C1", "user": "U_ME", "text": text},
        {"ts": "2.0", "channel": "C1", "user": "U_ME", "text": "real message"},
    ]
    assert [m["ts"] for m in slack_compute.normalize_messages(payload)] == ["2.0"]


def test_critical_channel_and_keywords_score(critical_config: dict) -> None:
    msg = slack_message("1.0", channel_name="incidents", text="prod outage now")
    result = slack_compute.score_message(msg, critical_config, "U_ME")
    assert result["score"] >= critical_config["weights"]["critical_channel"]
    assert any(r.startswith("keywords:") for r in result["reasons"])


def test_plain_message_filtered_by_min_score(critical_config: dict) -> None:
    msg = slack_message("1.0", channel_name="random-chat", text="hello team")
    assert slack_compute.rank_messages([msg], critical_config, "U_ME") == []


def test_mention_adds_score(critical_config: dict) -> None:
    base = slack_message("1.0", channel_name="random", text="hey")
    mention = slack_message("2.0", channel_name="random", text="hey <@U_ME>")
    assert slack_compute.score_message(mention, critical_config, "U_ME")["score"] == (
        slack_compute.score_message(base, critical_config, "U_ME")["score"]
        + critical_config["weights"]["mention_me"]
    )


def test_thread_reply_bonus_capped(critical_config: dict) -> None:
    msg = slack_message("1.0", channel_name="random", text="hi", reply_count=1000)
    result = slack_compute.score_message(msg, critical_config, "U_ME")
    assert result["score"] == (
        critical_config["weights"]["is_thread"] + critical_config["max_reply_bonus"]
    )


def test_rank_sorts_by_score_then_channel_then_ts(critical_config: dict) -> None:
    msgs = [
        slack_message("3.0", channel_name="random", text="prod down"),
        slack_message("1.0", channel_name="incidents", text="sev1 outage"),
        slack_message("2.0", channel_name="alerts", text="sev1 outage"),
    ]
    ranked = slack_compute.rank_messages(msgs, critical_config, "U_ME")
    assert ranked[0]["channel_name"] == "alerts"
    assert ranked[1]["channel_name"] == "incidents"
    assert ranked[-1]["channel_name"] == "random"


def test_top_n_limits_results(critical_config: dict) -> None:
    msgs = [
        slack_message(f"{i}.0", channel_name="incidents", text="sev1 outage")
        for i in range(20)
    ]
    assert (
        len(slack_compute.rank_messages(msgs, critical_config, "U_ME"))
        == critical_config["top_n"]
    )


def test_keyword_matching_is_word_boundary(critical_config: dict) -> None:
    assert slack_compute._keyword_hits("prod is down", critical_config) == [
        "down",
        "prod",
    ]
    # "prod" inside "product"/"reproduce" must not match.
    assert (
        slack_compute._keyword_hits("reproduce the product build", critical_config)
        == []
    )


def test_piped_mention_form_is_recognized(critical_config: dict) -> None:
    bare = slack_message("1.0", channel_name="random", text="ping <@U_ME>")
    piped = slack_message("2.0", channel_name="random", text="ping <@U_ME|or.hasson>")
    bare_score = slack_compute.score_message(bare, critical_config, "U_ME")["score"]
    piped_score = slack_compute.score_message(piped, critical_config, "U_ME")["score"]
    assert piped_score == bare_score == critical_config["weights"]["mention_me"]


def test_message_permalink_construction() -> None:
    assert (
        slack_compute.message_permalink("hiredscore", "C1", "1719640000.000100")
        == "https://hiredscore.slack.com/archives/C1/p1719640000000100"
    )
    # accepts a bare subdomain, a *.slack.com host, or a full URL
    assert (
        slack_compute.message_permalink("https://hiredscore.slack.com", "C1", "1.2")
        == "https://hiredscore.slack.com/archives/C1/p12"
    )
    assert slack_compute.message_permalink("", "C1", "1.2") == ""


def test_normalize_message_captures_sender() -> None:
    named = {
        "ts": "1.0",
        "channel": "C1",
        "user_name": "Alice",
        "user": "U1",
        "text": "x",
    }
    assert slack_compute.normalize_message(named, {})["sender"] == "Alice"
    id_only = {"ts": "1.0", "channel": "C1", "user": "U1", "text": "x"}
    assert slack_compute.normalize_message(id_only, {})["sender"] == "U1"
