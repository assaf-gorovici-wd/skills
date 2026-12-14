#!/usr/bin/env python3
"""Emit Snappy-compressed Prometheus remote_write (WriteRequest) bytes to stdout.

Pharos/Mimir ingestion expects protobuf + Snappy (same as Prometheus remote_write).
Use with curl:

  python3 generate_remote_write_body.py | curl -sS -X POST \\
    'https://api-ingestion.dev.wdpharos.io/api/v1/push' \\
    -H "Authorization: Bearer ${JWT}" \\
    -H "X-Scope-OrgID: default" \\
    -H "Content-Type: application/x-protobuf" \\
    -H "X-Prometheus-Remote-Write-Version: 0.1.0" \\
    --data-binary @-

CUST (customer) tier — print copy-paste examples for Auth Gateway token + ingestion:

  python3 generate_remote_write_body.py --examples

Requires: pip install python-snappy (not needed for --examples)
"""

from __future__ import annotations

import argparse
import struct
import sys
import time

# Pharos Metrics (CUST) — align with Metrics APIs / onboarding docs; confirm scope appData for your account.
CUST_AUTH_TOKEN_URL = "https://prod-us.auth.wdpharos.io/token"
CUST_INGESTION_PUSH_URL = "https://metrics-ingestion.produs.us.wdpharos.io/api/v1/push"
# Illustrative scope: openid + createnew + RSAKey + appData (env, app, cluster). Adjust after DPOE / sample code.
CUST_TOKEN_SCOPE_QUERY = (
    "openid%20createnew%20RSAKey%20appData:env=prod,app=grafana,cluster=us-west-2"
)


def print_cust_curl_examples() -> None:
    """Print shell examples: OAuth token (client_credentials) + remote_write to CUST ingestion."""
    script = "generate_remote_write_body.py"
    if sys.argv and sys.argv[0].endswith(".py"):
        script = sys.argv[0]
    print(
        f"""# -----------------------------------------------------------------------------
# 1) Pharos Authentication Gateway — get JWT (CUST / prod-us)
#    Set CLIENT_ID and CLIENT_SECRET from your onboarding (service account or API key).
#    Scope appData (env, app, cluster) must match your Pharos / DPOE setup — see Metrics sample code.
# -----------------------------------------------------------------------------
export CLIENT_ID='REPLACE_WITH_CLIENT_ID'
export CLIENT_SECRET='REPLACE_WITH_CLIENT_SECRET'

# id_token is the Bearer JWT for Metrics APIs / ingestion (requires jq).
export JWT=$(curl -sS -X POST \\
  '{CUST_AUTH_TOKEN_URL}?scope={CUST_TOKEN_SCOPE_QUERY}' \\
  -F "client_id=${{CLIENT_ID}}" \\
  -F "client_secret=${{CLIENT_SECRET}}" \\
  -F "grant_type=client_credentials" | jq -r '.id_token')

# -----------------------------------------------------------------------------
# 2) CUST metrics ingestion — remote_write Snappy body + Bearer token
# -----------------------------------------------------------------------------
python3 {script} | curl -sS -X POST \\
  '{CUST_INGESTION_PUSH_URL}' \\
  -H "Authorization: Bearer ${{JWT}}" \\
  -H "X-Scope-OrgID: default" \\
  -H "Content-Type: application/x-protobuf" \\
  -H "X-Prometheus-Remote-Write-Version: 0.1.0" \\
  --data-binary @- \\
  -w "\\nHTTP %{{http_code}}\\n"

# One-liner (after JWT is exported):
#   python3 {script} | curl -sS -X POST '{CUST_INGESTION_PUSH_URL}' -H "Authorization: Bearer ${{JWT}}" \\
#     -H "X-Scope-OrgID: default" -H "Content-Type: application/x-protobuf" \\
#     -H "X-Prometheus-Remote-Write-Version: 0.1.0" --data-binary @- -w "\\nHTTP %{{http_code}}\\n"
"""
    )


def _encode_varint(v: int) -> bytes:
    out = bytearray()
    while v > 0x7F:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    out.append(v & 0x7F)
    return bytes(out)


def _encode_string_field(field_num: int, s: str) -> bytes:
    b = s.encode("utf-8")
    key = (field_num << 3) | 2
    return _encode_varint(key) + _encode_varint(len(b)) + b


def _encode_double_field(field_num: int, d: float) -> bytes:
    key = (field_num << 3) | 1
    return _encode_varint(key) + struct.pack("<d", d)


def _encode_int64_field(field_num: int, i: int) -> bytes:
    key = (field_num << 3) | 0
    return _encode_varint(key) + _encode_varint(i)


def _encode_len_delim_field(field_num: int, payload: bytes) -> bytes:
    key = (field_num << 3) | 2
    return _encode_varint(key) + _encode_varint(len(payload)) + payload


def _encode_timeseries(
    labels: dict[str, str], value: float, timestamp_ms: int
) -> bytes:
    """Encode one `TimeSeries` message (labels + samples)."""
    parts = bytearray()
    for k, v in labels.items():
        label_msg = _encode_string_field(1, k) + _encode_string_field(2, v)
        parts.extend(_encode_len_delim_field(1, label_msg))
    sample_msg = _encode_double_field(1, value) + _encode_int64_field(2, timestamp_ms)
    parts.extend(_encode_len_delim_field(2, sample_msg))
    return bytes(parts)


def _encode_write_request(timeseries_payloads: list[bytes]) -> bytes:
    out = bytearray()
    for ts in timeseries_payloads:
        out.extend(_encode_len_delim_field(1, ts))
    return bytes(out)


def _compress_snappy(raw: bytes) -> bytes:
    try:
        import snappy
    except ImportError as e:
        print(
            "Missing dependency: pip install python-snappy",
            file=sys.stderr,
        )
        raise SystemExit(1) from e
    return snappy.compress(raw)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--examples",
        action="store_true",
        help="Print CUST Auth Gateway token + CUST ingestion curl examples (no binary output)",
    )
    p.add_argument(
        "--raw-protobuf",
        action="store_true",
        help="Write uncompressed protobuf (for debugging; do not use with Pharos)",
    )
    args = p.parse_args()

    if args.examples:
        print_cust_curl_examples()
        return

    ts_ms = int(time.time() * 1000)
    labels = {
        "__name__": "pharos_curl_push_test",
        "job": "curl_remote_write",
        "wd_owner": "example-team",
        "wd_service": "example-service",
        "wd_dc_physical": "us-west-2",
        "wd_env_physical": "nprd",
        "wd_logical_type": "example",
        "wd_platform": "example",
        "wd_dc_provider": "aws",
    }
    ts = _encode_timeseries(labels, value=1.0, timestamp_ms=ts_ms)
    wr = _encode_write_request([ts])
    out = wr if args.raw_protobuf else _compress_snappy(wr)
    sys.stdout.buffer.write(out)


if __name__ == "__main__":
    main()
