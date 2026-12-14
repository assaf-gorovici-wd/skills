#!/usr/bin/env python3
"""
Debug location / geocoding issues for Applications and Requisitions.

Connects to a local MongoDB seeded from a mongodb-data-sync export (no Atlas),
fetches the entity, reconstructs the
address string used for geocoding, and performs a DUAL LOOKUP -- showing
both the cached result (from shared_{env}.address_info) and a fresh HERE API
call side by side -- so the user can immediately classify the root cause.

Designed to run INSIDE a Docker container (application-service for app mode,
req-service for req mode) where HiredScore dependencies are available.

Usage (inside container):
    python /home/app/debug_location.py \
        --mode application \
        --account-id lbg_preprod \
        --application-id AFT143307_AFTCANDIDATE-6-1462191 \
        --environment production_de \
        --cell 0000 \
        --here-api-key YOUR_KEY
"""

import argparse
import json
import os
import sys

from datasync_fetch import (
    connect_mongo_client,
    patch_hs_mongo_to_local,
    require_database,
    resolve_credentials,
    setup_base_env,
)

# ---------------------------------------------------------------------------
# Debug logger
# ---------------------------------------------------------------------------

debug_logger = None


def init_debug_logger(enabled=True, output_dir=None):
    global debug_logger
    if not enabled:
        return
    try:
        from local_debug_logger import LocalDebugLogger

        debug_logger = LocalDebugLogger(
            service_name="location",
            output_dir=output_dir or "/tmp/hs_debug_logs",
        )
        print(f"[OK] Debug logger initialized -> {debug_logger.run_dir}")
    except Exception as e:
        print(f"[WARN] Could not initialize debug logger: {e}")


def log_step(name, data):
    if debug_logger:
        debug_logger.log_step(name, data)


# ---------------------------------------------------------------------------
# Environment setup
# ---------------------------------------------------------------------------


def setup_env(environment, cell, host, username, password):
    setup_base_env(environment, cell, host, username, password)
    os.environ.setdefault("MONGO_ENVIRONMENT", environment)
    os.environ.setdefault("SERVICES_ENVIRONMENT", environment)


def preseed_hs_config():
    """Pre-seed HSConfiguration's HS_CONFIG with minimal defaults.

    Full config loading (load_all_yamls) fails in local Docker containers
    because YAML files reference Jinja2 service_discovery variables that
    don't resolve outside deployed environments. Pre-seeding bypasses that.
    """
    try:
        sys.path.insert(0, "/opt/HSConfiguration")
        import config_loader

        env = os.environ.get("HIREDSCORE_ENVIRONMENT", "production")
        minimal = {
            "log_level": "INFO",
            "here_api_endpoint_v7": "https://geocode.search.hereapi.com/v1/geocode",
        }
        config_loader.HS_CONFIG = {
            "default": dict(minimal),
            env: dict(minimal),
        }
        print(f"[OK] Pre-seeded HS_CONFIG for env={env}")
    except Exception as e:
        print(f"[WARN] Could not pre-seed HS_CONFIG: {e}")


# ---------------------------------------------------------------------------
# HERE API patching
# ---------------------------------------------------------------------------


def patch_here_api(api_key):
    """Patch here_location_api_v7.get_location to use the provided API key."""
    try:
        from hs_gimme.here_location_api import here_location_api_v7

        def patched_get_location(address, country=None, language_id=None):
            api = here_location_api_v7.get_here_location_api(api_key=api_key)
            return api.search(address, country, language_id)

        here_location_api_v7.get_location = patched_get_location
        print("[OK] Patched HERE API with provided key")
        return True
    except Exception as e:
        print(f"[ERROR] Failed to patch HERE API: {e}")
        return False


# ---------------------------------------------------------------------------
# Address string reconstruction
# ---------------------------------------------------------------------------


def reconstruct_app_address(postal_address):
    """Reproduce location_info_line() logic. Tries to import the real
    function from hs_application_processor; falls back to local reimpl."""
    try:
        from hs_application_processor.enrichers.internal.samurai_json.utilities import (
            location_info_line,
            location_info_line_short,
        )

        full = location_info_line(postal_address)
        short = location_info_line_short(postal_address) if postal_address else None
        return full, short, "hs_application_processor"
    except Exception:
        pass

    # Fallback: reimplement location_info_line locally
    MIN_ADDRESS_LINE_LENGTH = 3
    if not postal_address:
        return None, None, "local_fallback"

    keys = ["municipality", "region", "country_code", "postal_code"]
    address_line = postal_address.get("address_line") or ""
    if isinstance(address_line, list):
        address_line = address_line[0] if address_line else ""
    if len(address_line.strip()) < MIN_ADDRESS_LINE_LENGTH:
        address_line = ""
    adr_values = []
    if address_line:
        adr_values.append(address_line)
    for key in keys:
        val = postal_address.get(key) or ""
        if isinstance(val, list):
            val = val[0] if val else ""
        if val and val not in address_line:
            adr_values.append(val)
    result = ", ".join([v for v in adr_values if v.strip()])

    short_keys = ["municipality", "region", "country_code"]
    short_vals = []
    for k in short_keys:
        v = postal_address.get(k) or ""
        if isinstance(v, list):
            v = v[0] if v else ""
        if v.strip():
            short_vals.append(v)
    short = ", ".join(short_vals)

    if not result or len(result) < 4:
        sda = postal_address.get("short_display_address")
        if sda and len(sda) > 3:
            result = sda
    return result.strip() if result else result, short, "local_fallback"


def reconstruct_req_address(req):
    """Reconstruct the address string that ReqAddressEnricher would build."""
    addresses = req.get("req_addresses") or []
    if not addresses:
        addr = req.get("address")
        if addr:
            addresses = [addr] if isinstance(addr, dict) else []

    results = []
    for addr in addresses:
        parts = []
        for field in ["street", "address_line", "city", "state", "postal_code"]:
            val = addr.get(field, "")
            if val:
                parts.append(str(val))
        country = addr.get("country") or addr.get("country_code") or ""
        if country:
            parts.append(str(country))
        full_addr = ", ".join(p for p in parts if p.strip())

        short_parts = []
        for field in ["city", "state", "country_code"]:
            val = addr.get(field, "")
            if val:
                short_parts.append(str(val))
        short_addr = ", ".join(p for p in short_parts if p.strip())

        results.append(
            {
                "full": full_addr,
                "short": short_addr,
                "country_code": addr.get("country_code") or addr.get("country") or "",
                "raw": addr,
            }
        )
    return results


# ---------------------------------------------------------------------------
# Geocoding: cached lookup (read-only)
# ---------------------------------------------------------------------------


def _normalize_country_code(country_code):
    """Convert country code to alpha3 (same as AddressInfoService)."""
    if not country_code:
        return None
    try:
        from hs_gimme.address_info_service.address_info_service import (
            convert_country_to_alpha3_code,
        )
        from hs_gimme.logging_service.logging_service import LoggingService

        result = convert_country_to_alpha3_code(country_code, LoggingService())
        return result.upper() if result else None
    except ImportError:
        return country_code.upper()


def lookup_cached(shared_db, address_name, country_code=None):
    """Read-only lookup in shared_{env}.address_info."""
    normalized = address_name.lower()
    cc = _normalize_country_code(country_code)
    query = {"address_name": normalized}
    if cc:
        query["country_code"] = cc
    result = shared_db.address_info.find_one(query)
    if not result and cc:
        result = shared_db.address_info.find_one({"address_name": normalized})
    return result


# ---------------------------------------------------------------------------
# Geocoding: fresh HERE API call (no DB writes)
# ---------------------------------------------------------------------------


def lookup_fresh(environment, account_id, address_name, country_code=None):
    """Call HERE API directly with do_persist_results=False.

    Bypasses AddressInfoService.get_address_info_by_name (which tries the
    DB first) and calls _get_address_from_coordinates directly so we go
    straight to the HERE API.  do_persist_results=False ensures nothing
    is written to production MongoDB.
    """
    try:
        from hs_gimme.address_info_service.address_info_service import (
            AddressInfoService,
            convert_country_to_alpha3_code,
        )
        from hs_gimme.here_location_api import here_location_api_v7
        from hs_gimme.logging_service.logging_service import LoggingService

        logger = LoggingService()

        # Normalize country code the same way the real service does
        normalized_cc = convert_country_to_alpha3_code(country_code, logger)
        if normalized_cc:
            normalized_cc = normalized_cc.upper()

        svc = AddressInfoService(
            account_id=account_id,
            logging_service=logger,
            db=None,
            location_api=here_location_api_v7,
            do_persist_results=False,
        )
        result = svc._get_address_from_coordinates(address_name, normalized_cc)
        return result
    except Exception as e:
        print(f"[ERROR] Fresh HERE API call failed: {e}")
        import traceback

        traceback.print_exc()
        return None


# ---------------------------------------------------------------------------
# Distance computation
# ---------------------------------------------------------------------------


def compute_distance(coord1, coord2, unit="mi"):
    """Compute haversine distance. coord = (lat, lon)."""
    try:
        from haversine import haversine

        return haversine(coord1, coord2, unit=unit)
    except ImportError:
        # Fallback using math
        import math

        lat1, lon1 = math.radians(coord1[0]), math.radians(coord1[1])
        lat2, lon2 = math.radians(coord2[0]), math.radians(coord2[1])
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        a = (
            math.sin(dlat / 2) ** 2
            + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
        )
        c = 2 * math.asin(math.sqrt(a))
        r_mi = 3956
        r_km = 6371
        if unit == "mi":
            return r_mi * c
        return r_km * c


def get_distance_bucket(distance_km, buckets=None):
    """Map distance (km) to a bucket (meters). Returns (bucket, display)."""
    if buckets is None:
        try:
            from hs_application_processor.enrichers.application_distance_enricher import (
                DEFAULT_DISTANCE_BUCKETS,
            )

            buckets = DEFAULT_DISTANCE_BUCKETS
        except Exception:
            buckets = [25000, 50000, 100000, 200000, 500000, 1000000, 2000000, 5000000]

    distance_m = distance_km * 1000
    for b in buckets:
        if distance_m <= b:
            return b, f"within {int(b / 1000)} miles"
    return 999999999, "very far"


# ---------------------------------------------------------------------------
# Coordinate extraction helpers
# ---------------------------------------------------------------------------


def extract_coords(geocode_result):
    """Extract (lat, lon) from a geocode result dict."""
    if not geocode_result:
        return None
    coords = geocode_result.get("coordinates", {})
    lat = coords.get("latitude")
    lon = coords.get("longtitude") or coords.get("longitude")
    if lat is not None and lon is not None:
        return (lat, lon)
    return None


def extract_resolved_address(geocode_result):
    """Extract a human-readable resolved address."""
    if not geocode_result:
        return "N/A"
    parts = []
    for field in ["address_line", "municipality", "region", "country_code"]:
        val = geocode_result.get(field)
        if val:
            parts.append(str(val))
    return ", ".join(parts) if parts else "N/A"


# ---------------------------------------------------------------------------
# Display helpers
# ---------------------------------------------------------------------------


def print_section(title):
    print(f"\n{'=' * 70}")
    print(title)
    print(f"{'=' * 70}")


def print_postal_address(postal_address):
    if not postal_address:
        print("  (no postal_address)")
        return
    for field in [
        "address_line",
        "municipality",
        "region",
        "country_code",
        "postal_code",
        "short_display_address",
    ]:
        val = postal_address.get(field, "")
        print(f"  {field:25s} '{val}'")


def print_geocode_result(label, result, prefix="  "):
    if not result:
        print(f"{prefix}{label}: NOT FOUND")
        return
    coords = extract_coords(result)
    resolved = extract_resolved_address(result)
    print(f"{prefix}{label}:")
    if coords:
        print(f"{prefix}  coordinates:  ({coords[0]}, {coords[1]})")
    else:
        print(f"{prefix}  coordinates:  NONE")
    print(f"{prefix}  resolved to:  {resolved}")


def print_comparison_table(address_str, cached, fresh, req_coords=None):
    """Print side-by-side comparison of cached vs fresh results."""
    cached_coords = extract_coords(cached)
    fresh_coords = extract_coords(fresh)
    cached_resolved = extract_resolved_address(cached)
    fresh_resolved = extract_resolved_address(fresh)

    print(f'\n  Address string: "{address_str}"')
    print(f"  {'':17s} | {'CACHED (address_info)':30s} | {'FRESH (HERE API live)':30s}")
    print(f"  {'-' * 17}-+-{'-' * 30}-+-{'-' * 30}")

    # Coordinates
    c_str = (
        f"({cached_coords[0]:.4f}, {cached_coords[1]:.4f})" if cached_coords else "NONE"
    )
    f_str = (
        f"({fresh_coords[0]:.4f}, {fresh_coords[1]:.4f})" if fresh_coords else "NONE"
    )
    print(f"  {'Coordinates':17s} | {c_str:30s} | {f_str:30s}")

    # Resolved to
    print(f"  {'Resolved to':17s} | {cached_resolved:30s} | {fresh_resolved:30s}")

    # Distance to req
    if req_coords:
        if cached_coords:
            c_dist = compute_distance(cached_coords, req_coords, "mi")
            c_dist_str = f"{c_dist:.1f} mi"
        else:
            c_dist_str = "N/A"
        if fresh_coords:
            f_dist = compute_distance(fresh_coords, req_coords, "mi")
            f_dist_str = f"{f_dist:.1f} mi"
        else:
            f_dist_str = "N/A"
        print(f"  {'Distance to req':17s} | {c_dist_str:30s} | {f_dist_str:30s}")

        # Buckets
        if cached_coords:
            c_km = compute_distance(cached_coords, req_coords, "km")
            c_bucket, c_bucket_str = get_distance_bucket(c_km)
            c_b_display = f"{c_bucket} ({c_bucket_str})"
        else:
            c_b_display = "N/A"
        if fresh_coords:
            f_km = compute_distance(fresh_coords, req_coords, "km")
            f_bucket, f_bucket_str = get_distance_bucket(f_km)
            f_b_display = f"{f_bucket} ({f_bucket_str})"
        else:
            f_b_display = "N/A"
        print(f"  {'Bucket':17s} | {c_b_display:30s} | {f_b_display:30s}")


# ---------------------------------------------------------------------------
# Bug classification
# ---------------------------------------------------------------------------


def classify_bug(cached, fresh, stored_location=None):
    """Classify the bug based on cached vs fresh comparison."""
    cached_coords = extract_coords(cached)
    fresh_coords = extract_coords(fresh)

    if not cached_coords and not fresh_coords:
        return "UNKNOWN", "Both cached and fresh lookups returned no coordinates."

    if not cached_coords and fresh_coords:
        return "CACHE_MISS", (
            "No cached geocoding result found. A fresh HERE API call returned valid "
            "coordinates. The address was likely never geocoded, or uses a different "
            "normalization in the cache."
        )

    if cached_coords and not fresh_coords:
        return "HERE_API_FAILURE", (
            "Cached result exists but fresh HERE API call returned nothing. "
            "The API key may be invalid, or HERE API cannot resolve this address."
        )

    coord_distance = compute_distance(cached_coords, fresh_coords, "km")

    if coord_distance > 5:
        return "BAD_CACHE_ENTRY", (
            f"Cached and fresh results differ significantly ({coord_distance:.1f} km apart). "
            f"The cache entry is stale or was geocoded from a bad address string. "
            f"Action: delete the bad cache entry in production and re-process the entity."
        )

    # Same coordinates (within 5km) -- check if stored location is different
    if stored_location:
        stored_coords = (
            stored_location.get("latitude"),
            stored_location.get("longitude"),
        )
        if stored_coords[0] is not None and stored_coords[1] is not None:
            stored_vs_fresh = compute_distance(stored_coords, fresh_coords, "km")
            if stored_vs_fresh > 5:
                return "ENRICHMENT_BUG", (
                    f"Both cached and fresh geocoding return similar coordinates, but "
                    f"the stored location on the entity differs ({stored_vs_fresh:.1f} km). "
                    f"The enrichment pipeline may have used different data. "
                    f"Action: debug with the debug-application-service skill."
                )

    return "BAD_ADDRESS_STRING", (
        "Both cached and fresh results return the same (possibly wrong) coordinates. "
        "The issue is in the address string construction, not the cache. "
        "Action: fix the address_line or location_info_line logic."
    )


# ---------------------------------------------------------------------------
# Application mode
# ---------------------------------------------------------------------------


def run_application_mode(args, client, password, host, username):
    environment = args.environment
    account_id = args.account_id
    app_id = args.application_id

    # Connect to account DB
    account_db_name = f"{account_id}_{environment}"
    account_db = client[account_db_name]
    account_db.command("ping")
    print(f"[OK] Connected to {account_db_name}")

    # Connect to shared DB
    shared_db_name = f"shared_{environment}"
    shared_db = client[shared_db_name]
    shared_db.command("ping")
    print(f"[OK] Connected to {shared_db_name}")

    # Fetch application
    print_section("FETCHING DATA")
    app = account_db.application.find_one({"_id": app_id})
    if not app:
        print(
            f"[ERROR] Application {app_id} not found in {account_db_name}.application"
        )
        sys.exit(1)
    print(f"[OK] Application: {app['_id']}")

    log_step(
        "entity_fetched",
        {
            "mode": "application",
            "application_id": app["_id"],
            "account_id": account_id,
            "environment": environment,
        },
    )

    # Auto-detect req ID
    req_id = args.req_id
    if not req_id:
        for field in ["req_id", "job_req_id", "requisition_id"]:
            req_id = app.get(field)
            if req_id:
                break
    req = None
    if req_id:
        req = account_db.req.find_one({"_id": req_id})
        if req:
            print(f"[OK] Req: {req['_id']}")
        else:
            print(f"[WARN] Req {req_id} not found")

    # Show current state
    print_section("CURRENT STATE")
    contact_info = app.get("samurai_json", {}).get("contact_info", {})
    postal_address = contact_info.get("postal_address", {})
    current_location = contact_info.get("location", {})
    enrichment = app.get("application_enrichment", {})

    print("  postal_address:")
    print_postal_address(postal_address)
    print(f"\n  current location:  {json.dumps(current_location)}")
    print(f"  air_distance:      {enrichment.get('air_distance')}")
    print(f"  location_score:    {enrichment.get('location_score')}")
    print(f"  distance_bucket:   {enrichment.get('distance_bucket')}")

    log_step(
        "current_state",
        {
            "postal_address": postal_address,
            "current_location": current_location,
            "enrichment": {
                "air_distance": enrichment.get("air_distance"),
                "location_score": enrichment.get("location_score"),
                "distance_bucket": enrichment.get("distance_bucket"),
            },
        },
    )

    # Reconstruct address
    print_section("ADDRESS RECONSTRUCTION")
    address_to_geocode = args.address_override
    source = "user_override"
    short_address = None
    if not address_to_geocode:
        address_to_geocode, short_address, source = reconstruct_app_address(
            postal_address
        )
    print(f'  address string:  "{address_to_geocode}"  (source: {source})')
    if short_address:
        print(f'  short address:   "{short_address}"')

    country_code = postal_address.get("country_code", "")
    print(f'  country_code:    "{country_code}"')

    log_step(
        "address_reconstruction",
        {
            "address_string": address_to_geocode,
            "short_address": short_address,
            "country_code": country_code,
            "source": source,
        },
    )

    if not address_to_geocode:
        print("[ERROR] Could not reconstruct address string. Nothing to geocode.")
        sys.exit(1)

    if args.dry_run:
        print("\n[DRY RUN] Stopping before geocoding lookups.")
        return

    # Dual lookup
    print_section("GEOCODING: DUAL LOOKUP")

    # 1. Cached result
    print("\n  [CACHED] Looking up shared_{env}.address_info...")
    cached = lookup_cached(shared_db, address_to_geocode, country_code)
    print_geocode_result("CACHED", cached)
    log_step("cached_geocode", cached or {"status": "not_found"})

    # 2. Fresh HERE API result
    fresh = None
    if not args.cache_only:
        print(f'\n  [FRESH] Calling HERE API for "{address_to_geocode}"...')
        fresh = lookup_fresh(environment, account_id, address_to_geocode, country_code)
        print_geocode_result("FRESH", fresh)
        log_step("fresh_geocode", fresh or {"status": "api_returned_nothing"})
    else:
        print("\n  [SKIPPED] Fresh HERE API call (--cache-only)")

    # Req coordinates for distance comparison
    req_coords = None
    if req:
        raw_locs = req.get("raw_location", [])
        if raw_locs and "location" in raw_locs[0]:
            req_coords = tuple(raw_locs[0]["location"])
            req_addr = raw_locs[0].get("address", "?")
            print(f"\n  Req location: {req_coords}  ({req_addr})")

    # Comparison table
    if cached or fresh:
        print_section("COMPARISON")
        print_comparison_table(address_to_geocode, cached, fresh, req_coords)

    # Classification
    print_section("DIAGNOSIS")
    bug_type, explanation = classify_bug(cached, fresh, current_location)
    print(f"  Type: {bug_type}")
    print(f"  {explanation}")

    log_step(
        "comparison",
        {
            "bug_type": bug_type,
            "explanation": explanation,
            "cached_coords": list(extract_coords(cached))
            if extract_coords(cached)
            else None,
            "fresh_coords": list(extract_coords(fresh))
            if extract_coords(fresh)
            else None,
            "req_coords": list(req_coords) if req_coords else None,
        },
    )

    # Suggestions
    print_section("SUGGESTIONS")
    suggestions = _generate_suggestions(
        bug_type,
        address_to_geocode,
        country_code,
        environment,
        app_id,
        shared_db_name,
    )
    for i, s in enumerate(suggestions, 1):
        print(f"  {i}. {s}")

    if debug_logger:
        print(f"\nDebug logs saved to: {debug_logger.run_dir}")


# ---------------------------------------------------------------------------
# Req mode
# ---------------------------------------------------------------------------


def run_req_mode(args, client, password, host, username):
    environment = args.environment
    account_id = args.account_id
    req_id = args.req_id

    if not req_id:
        print("[ERROR] --req-id is required in req mode")
        sys.exit(1)

    account_db_name = f"{account_id}_{environment}"
    account_db = client[account_db_name]
    account_db.command("ping")
    print(f"[OK] Connected to {account_db_name}")

    shared_db_name = f"shared_{environment}"
    shared_db = client[shared_db_name]
    shared_db.command("ping")
    print(f"[OK] Connected to {shared_db_name}")

    # Fetch req
    print_section("FETCHING DATA")
    req = account_db.req.find_one({"_id": req_id})
    if not req:
        print(f"[ERROR] Req {req_id} not found in {account_db_name}.req")
        sys.exit(1)
    print(f"[OK] Req: {req['_id']}")

    log_step(
        "entity_fetched",
        {
            "mode": "req",
            "req_id": req["_id"],
            "account_id": account_id,
            "environment": environment,
        },
    )

    # Show current state
    print_section("CURRENT STATE")
    raw_locations = req.get("raw_location", [])
    req_addresses = req.get("req_addresses", [])
    country = req.get("country")

    print(f"  country:        {country}")
    print(f"  raw_location:   {json.dumps(raw_locations, default=str)}")
    print(f"  req_addresses:  {json.dumps(req_addresses, default=str)}")

    log_step(
        "current_state",
        {
            "raw_location": raw_locations,
            "req_addresses": req_addresses,
            "country": country,
        },
    )

    # Reconstruct address(es)
    print_section("ADDRESS RECONSTRUCTION")
    if args.address_override:
        addresses = [
            {
                "full": args.address_override,
                "short": args.address_override,
                "country_code": country or "",
                "raw": {"override": True},
            }
        ]
    else:
        addresses = reconstruct_req_address(req)

    if not addresses:
        print("[ERROR] No addresses could be reconstructed from the req.")
        sys.exit(1)

    for i, addr in enumerate(addresses):
        print(f"  Address {i + 1}:")
        print(f'    full:         "{addr["full"]}"')
        print(f'    short:        "{addr["short"]}"')
        print(f'    country_code: "{addr["country_code"]}"')

    log_step("address_reconstruction", {"addresses": addresses})

    if args.dry_run:
        print("\n[DRY RUN] Stopping before geocoding lookups.")
        return

    # Dual lookup for each address
    for i, addr in enumerate(addresses):
        address_str = addr["full"]
        cc = addr["country_code"]
        if not address_str:
            continue

        print_section(f"GEOCODING: ADDRESS {i + 1}")
        print(f'  "{address_str}" (country: {cc})')

        # Cached
        print(f"\n  [CACHED] Looking up shared_{environment}.address_info...")
        cached = lookup_cached(shared_db, address_str, cc)
        print_geocode_result("CACHED", cached, "    ")
        log_step(f"cached_geocode_addr{i + 1}", cached or {"status": "not_found"})

        # Fresh
        fresh = None
        if not args.cache_only:
            print("\n  [FRESH] Calling HERE API...")
            fresh = lookup_fresh(environment, account_id, address_str, cc)
            print_geocode_result("FRESH", fresh, "    ")
            log_step(
                f"fresh_geocode_addr{i + 1}",
                fresh or {"status": "api_returned_nothing"},
            )

        # Comparison
        if cached or fresh:
            print_comparison_table(address_str, cached, fresh)

        # Classification
        bug_type, explanation = classify_bug(cached, fresh)
        print(f"\n  DIAGNOSIS: {bug_type}")
        print(f"  {explanation}")

        log_step(
            f"comparison_addr{i + 1}",
            {
                "address": address_str,
                "bug_type": bug_type,
                "explanation": explanation,
            },
        )

    # Suggestions
    print_section("SUGGESTIONS")
    # Use first address for suggestion generation
    first_addr = addresses[0]["full"] if addresses else ""
    first_cc = addresses[0]["country_code"] if addresses else ""
    suggestions = _generate_suggestions(
        bug_type,
        first_addr,
        first_cc,
        environment,
        req_id,
        shared_db_name,
    )
    for i, s in enumerate(suggestions, 1):
        print(f"  {i}. {s}")

    if debug_logger:
        print(f"\nDebug logs saved to: {debug_logger.run_dir}")


# ---------------------------------------------------------------------------
# Suggestion generation
# ---------------------------------------------------------------------------


def _generate_suggestions(
    bug_type, address_str, country_code, environment, entity_id, shared_db_name
):
    suggestions = []
    normalized = address_str.lower() if address_str else ""

    if bug_type == "BAD_CACHE_ENTRY":
        suggestions.append(
            f"Delete bad cache entry: {shared_db_name}.address_info "
            f'where address_name="{normalized}"'
            + (f' and country_code="{country_code.upper()}"' if country_code else "")
        )
        suggestions.append(f"Re-process entity {entity_id}")
    elif bug_type == "BAD_ADDRESS_STRING":
        suggestions.append(
            "Fix the address construction logic (location_info_line for apps, "
            "req address builder for reqs)"
        )
        suggestions.append(
            "Check if postal_address.address_line contains garbage data (single chars, etc.)"
        )
    elif bug_type == "ENRICHMENT_BUG":
        suggestions.append(
            "Debug the enrichment pipeline using the debug-application-service skill"
        )
        suggestions.append("Check if the enricher used a different address source")
    elif bug_type == "CACHE_MISS":
        suggestions.append(
            f"Re-process entity {entity_id} to trigger geocoding and populate the cache"
        )
    elif bug_type == "HERE_API_FAILURE":
        suggestions.append("Verify the HERE API key is valid")
        suggestions.append(
            "Try --address-override with a simpler address to test the API"
        )

    suggestions.append("Use --address-override to test alternative address strings")

    return suggestions


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------


def parse_args():
    parser = argparse.ArgumentParser(
        description="Debug location/geocoding issues for applications and requisitions."
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=["application", "req"],
        help="Debug mode: application or req",
    )
    parser.add_argument("--account-id", required=True, help="Account ID")
    parser.add_argument("--environment", required=True, help="Environment name")
    parser.add_argument("--cell", required=True, help="Cell ID")
    parser.add_argument(
        "--application-id", help="Application _id (required for application mode)"
    )
    parser.add_argument("--req-id", help="Requisition _id (required for req mode)")
    parser.add_argument(
        "--host", help="Deprecated/ignored (local seeded Mongo via LOCAL_MONGO_URI)"
    )
    parser.add_argument("--username", help="Override MongoDB username")
    parser.add_argument(
        "--here-api-key",
        default=os.environ.get("HERE_API_KEY"),
        help="HERE API key for fresh geocoding lookups",
    )
    parser.add_argument(
        "--address-override", help="Manually specify an address string to geocode"
    )
    parser.add_argument(
        "--cache-only",
        action="store_true",
        help="Skip fresh HERE API call; only show cached data",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show current state without running geocoding lookups",
    )
    parser.add_argument(
        "--no-debug-logs", action="store_true", help="Disable debug logging to disk"
    )
    parser.add_argument("--debug-logs-dir", help="Override debug log output directory")
    return parser.parse_args()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    args = parse_args()

    # Validate mode-specific args
    if args.mode == "application" and not args.application_id:
        print("[ERROR] --application-id is required in application mode")
        sys.exit(1)
    if args.mode == "req" and not args.req_id:
        print("[ERROR] --req-id is required in req mode")
        sys.exit(1)

    # HERE API key check
    if not args.here_api_key and not args.cache_only and not args.dry_run:
        print(
            "[WARN] No HERE API key provided. Use --here-api-key or set HERE_API_KEY env var."
        )
        print("       Running in --cache-only mode.")
        args.cache_only = True

    # Password (local seeded mongo has no auth)
    password = os.environ.get("DEBUG_MONGO_PASSWORD", "")

    # Resolve credentials (local seeded mongo)
    host, username = resolve_credentials(
        args.environment,
        args.cell,
        password,
        username_override=args.username,
        host_override=args.host,
    )

    init_debug_logger(
        enabled=not args.no_debug_logs,
        output_dir=args.debug_logs_dir,
    )

    # Setup env, pre-seed config, and patch HERE API
    setup_env(args.environment, args.cell, host, username, password)
    preseed_hs_config()

    if args.here_api_key:
        patch_here_api(args.here_api_key)

    # Connect to the local seeded MongoDB
    print_section("CONNECTING")
    client = connect_mongo_client(host, username, password)
    patch_hs_mongo_to_local()
    require_database(client, f"{args.account_id}_{args.environment}")
    require_database(client, f"shared_{args.environment}")

    # Run the appropriate mode
    if args.mode == "application":
        run_application_mode(args, client, password, host, username)
    else:
        run_req_mode(args, client, password, host, username)


if __name__ == "__main__":
    main()
