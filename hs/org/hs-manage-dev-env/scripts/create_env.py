#!/usr/bin/env python3
"""Create a HiredScore dev environment via the Dev Env API.

Usage:
    # From a JSON file:
    uv run python scripts/create_env.py --file env.json

    # Inline JSON:
    uv run python scripts/create_env.py --json '{"name":"my-env","email":"you@workday.com","services":[{"name":"screenit"}]}'

    # Pipe from stdin:
    echo '{"name":"my-env",...}' | uv run python scripts/create_env.py
"""

# /// script
# requires-python = ">=3.11"
# dependencies = ["httpx"]
# ///

import argparse
import json
import sys

import httpx

API_BASE = "https://dev-env.omcomcom.com"


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a dev environment")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--file", "-f", help="Path to JSON body file")
    group.add_argument("--json", "-j", help="JSON body as a string")
    args = parser.parse_args()

    if args.file:
        with open(args.file) as fh:
            body = json.load(fh)
    elif args.json:
        body = json.loads(args.json)
    elif not sys.stdin.isatty():
        body = json.load(sys.stdin)
    else:
        parser.print_help()
        sys.exit(1)

    print(f"Creating env '{body.get('name')}'...")
    print(f"  services: {[s['name'] for s in body.get('services', [])]}")
    if body.get("databases"):
        print(f"  databases: {[d['name'] for d in body['databases']]}")
    if body.get("messageBrokers"):
        print(f"  messageBrokers: {[b['name'] for b in body['messageBrokers']]}")
    print()

    response = httpx.post(
        f"{API_BASE}/api/v1/envs",
        json=body,
        timeout=30,
    )

    if response.status_code in (200, 201, 202):
        data = response.json()
        print("✅ Environment created successfully")
        if data.get("appUrl"):
            print(f"   URL: {data['appUrl']}")
        if data.get("mongodbUrl"):
            print(f"   MongoDB: {data['mongodbUrl']}")
        print(f"\nFull response:\n{json.dumps(data, indent=2)}")
    else:
        print(f"❌ Error {response.status_code}: {response.text}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
