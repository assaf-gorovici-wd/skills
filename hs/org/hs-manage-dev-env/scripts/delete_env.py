#!/usr/bin/env python3
"""Delete a HiredScore dev environment via the Dev Env API.

Usage:
    uv run python scripts/delete_env.py --name my-env
"""

# /// script
# requires-python = ">=3.11"
# dependencies = ["httpx"]
# ///

import argparse
import sys

import httpx

API_BASE = "https://dev-env.omcomcom.com"


def main() -> None:
    parser = argparse.ArgumentParser(description="Delete a dev environment")
    parser.add_argument("--name", "-n", required=True, help="Environment name")
    args = parser.parse_args()

    print(f"Deleting env '{args.name}'...")

    response = httpx.delete(
        f"{API_BASE}/api/v1/envs/{args.name}",
        timeout=30,
    )

    if response.status_code in (200, 202, 204):
        print(f"✅ Environment '{args.name}' deleted successfully")
    else:
        print(f"❌ Error {response.status_code}: {response.text}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
