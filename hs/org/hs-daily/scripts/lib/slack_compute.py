import re
from functools import lru_cache

from lib._constants import DEFAULT_SLACK_TOP_N, SCORE_DIGITS

_DEFAULT_MAX_REPLY_BONUS = 10


@lru_cache(maxsize=256)
def _word_boundary_re(tokens: tuple[str, ...]) -> re.Pattern[str] | None:
    parts = [re.escape(token) for token in tokens if token]
    if not parts:
        return None
    return re.compile(r"\b(?:" + "|".join(parts) + r")\b", re.IGNORECASE)


_SYSTEM_NOISE = (
    "has joined the channel",
    "has left the channel",
    "has joined the group",
    "set the channel topic",
    "set the channel purpose",
    "set the channel description",
)


def _is_noise(text: str) -> bool:
    low = text.strip().lower()
    return any(token in low for token in _SYSTEM_NOISE)


def _hit_source(hit: object) -> dict | None:
    if not isinstance(hit, dict):
        return None
    source = hit.get("_source") if "_source" in hit else hit
    return source if isinstance(source, dict) else None


def _candidate_hits(payload: object) -> list[object]:
    if isinstance(payload, dict):
        hits = (payload.get("hits") or {}).get("hits")
        return hits if isinstance(hits, list) else []
    return payload if isinstance(payload, list) else []


def extract_hits(payload: object) -> list[dict]:
    return [
        src for hit in _candidate_hits(payload) if (src := _hit_source(hit)) is not None
    ]


def channel_map(payload: object) -> dict[str, str]:
    out: dict[str, str] = {}
    for channel in extract_hits(payload):
        cid = str(channel.get("id") or "")
        if cid:
            out[cid] = str(channel.get("name") or channel.get("name_normalized") or "")
    return out


def normalize_message(src: dict, channels: dict[str, str]) -> dict:
    cid = str(src.get("channel") or src.get("channel_id") or "")
    return {
        "ts": str(src.get("ts") or ""),
        "channel_id": cid,
        "channel_name": str(src.get("channel_name") or channels.get(cid) or ""),
        "sender": str(src.get("user_name") or src.get("user") or ""),
        "text": str(src.get("text") or ""),
        "reply_count": int(src.get("reply_count") or 0),
        "permalink": str(src.get("permalink") or ""),
    }


def normalize_messages(
    payload: object, channels: dict[str, str] | None = None
) -> list[dict]:
    by_id: dict[tuple[str, str], dict] = {}
    for src in extract_hits(payload):
        message = normalize_message(src, channels or {})
        if not message["ts"] or _is_noise(message["text"]):
            continue
        by_id.setdefault((message["channel_id"], message["ts"]), message)
    return sorted(by_id.values(), key=lambda m: (m["ts"], m["channel_id"]))


def message_permalink(workspace: str, channel_id: str, ts: str) -> str:
    # Build a Slack archive link when the cached message has no permalink.
    # Accepts "hiredscore", "hiredscore.slack.com", or a full https URL.
    if not (workspace and channel_id and ts):
        return ""
    host = workspace.removeprefix("https://").removeprefix("http://").rstrip("/")
    if not host.endswith(".slack.com"):
        host = f"{host.split('.', 1)[0]}.slack.com"
    return f"https://{host}/archives/{channel_id}/p{ts.replace('.', '')}"


def _channel_is_critical(name: str, cfg: dict) -> bool:
    pattern = _word_boundary_re(tuple(cfg.get("critical_channels", [])))
    return bool(pattern and pattern.search(name))


def _keyword_hits(text: str, cfg: dict) -> list[str]:
    hits = set()
    for keyword in cfg.get("keywords", []):
        pattern = _word_boundary_re((keyword,))
        if pattern and pattern.search(text):
            hits.add(keyword)
    return sorted(hits)


def _has_broadcast(text: str, cfg: dict) -> bool:
    low = text.lower()
    return any(token.lower() in low for token in cfg.get("broadcast_tokens", []))


def _mentions_me(text: str, slack_user_id: str) -> bool:
    if not slack_user_id:
        return False
    # Slack encodes mentions as <@ID> or the legacy <@ID|handle>.
    return re.search(rf"<@{re.escape(slack_user_id)}(?:\|[^>]+)?>", text) is not None


def _reply_bonus(reply_count: int, cfg: dict) -> float:
    weights = cfg.get("weights", {})
    raw = weights.get("thread_reply_count", 0) * reply_count
    return min(raw, cfg.get("max_reply_bonus", _DEFAULT_MAX_REPLY_BONUS))


def _add_if_positive(
    score: float, reasons: list[str], amount: float, reason: str
) -> float:
    if amount <= 0:
        return score
    reasons.append(reason)
    return score + amount


def score_message(msg: dict, cfg: dict, slack_user_id: str) -> dict:
    weights = cfg.get("weights", {})
    score = 0.0
    reasons: list[str] = []
    if _channel_is_critical(msg["channel_name"], cfg):
        score = _add_if_positive(
            score, reasons, weights.get("critical_channel", 0), "critical-channel"
        )
    if hits := _keyword_hits(msg["text"], cfg):
        score = _add_if_positive(
            score,
            reasons,
            weights.get("keyword", 0) * len(hits),
            "keywords:" + ",".join(hits),
        )
    if _has_broadcast(msg["text"], cfg):
        score = _add_if_positive(
            score, reasons, weights.get("broadcast", 0), "broadcast"
        )
    if _mentions_me(msg["text"], slack_user_id):
        score = _add_if_positive(
            score, reasons, weights.get("mention_me", 0), "mention"
        )
    if msg["reply_count"] > 0:
        amount = weights.get("is_thread", 0) + _reply_bonus(msg["reply_count"], cfg)
        score = _add_if_positive(score, reasons, amount, f"thread:{msg['reply_count']}")
    return {"score": round(score, SCORE_DIGITS), "reasons": reasons}


def rank_messages(messages: list[dict], cfg: dict, slack_user_id: str) -> list[dict]:
    scored = []
    for msg in messages:
        result = score_message(msg, cfg, slack_user_id)
        if result["score"] >= cfg.get("min_score", 1):
            scored.append(
                {**msg, "score": result["score"], "reasons": result["reasons"]}
            )
    scored.sort(key=lambda m: (-m["score"], m["channel_name"], m["ts"]))
    return scored[: cfg.get("top_n", DEFAULT_SLACK_TOP_N)]
