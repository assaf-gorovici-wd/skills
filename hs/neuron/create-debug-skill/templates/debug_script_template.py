#!/usr/bin/env python3
"""
Debug a specific {ENTITY_DISPLAY_NAME} through the {SERVICE_DISPLAY_NAME} pipeline.

Connects to a local MongoDB seeded from a mongodb-data-sync export (no Atlas),
fetches the {ENTITY_DISPLAY_NAME}, and runs the full processing pipeline
with debug logging.

Designed to run INSIDE the {ECR_IMAGE_NAME} Docker container where all
HiredScore dependencies are available.

Usage (inside container):
    python /home/app/debug_{SERVICE_NAME}.py \\
        --account-id <ACCOUNT_ID> \\
        --{ENTITY_ID_ARG} <ENTITY_ID> \\
        --environment <ENV> \\
        --cell <CELL>

=== TEMPLATE INSTRUCTIONS ===
Replace all {PLACEHOLDER} tokens with service-specific values.
Search for "# === SERVICE-SPECIFIC:" comments and fill in.
Delete this instructions block when done.
=============================
"""

import argparse
import json
import os
import re as re_module
import runpy
import sys
import time
from copy import deepcopy
from datetime import datetime

from aws_context import apply_runtime_aws_context
from datasync_fetch import (
    # Use connect_mongo_client for multi-DB access (application_service pattern)
    # Use connect_mongo_db for single-DB access (candidate_parsing / req_processor pattern)
    connect_mongo_db,
    # Redirects HS internal Mongo client factories to the local seeded instance.
    patch_hs_mongo_to_local,
    resolve_credentials,
    setup_base_env,
)

# ---------------------------------------------------------------------------
# JSON serializer for MongoDB types
# ---------------------------------------------------------------------------


def json_serializer(obj):
    if isinstance(obj, datetime):
        return obj.isoformat()
    if hasattr(obj, "__str__"):
        return str(obj)
    return f"<{type(obj).__name__}>"


# ---------------------------------------------------------------------------
# Set env vars that HS modules read at import time
# ---------------------------------------------------------------------------


def setup_env(environment, cell, password, username, host):
    """Set base + service-specific env vars BEFORE any HS imports."""
    apply_runtime_aws_context(environment, cell)
    setup_base_env(environment, cell, host, username, password)
    os.environ.setdefault("HS_CONFIGURATION_FOLDER", "/opt/HSConfiguration")

    # === SERVICE-SPECIFIC: ENV VARS ===
    # Add service-specific env vars here. Examples from existing skills:
    #
    # application_service:
    #   os.environ["HS_ENRICHER_CACHE_MGR_ENABLED"] = "0"
    #   os.environ.setdefault("SERVICES_ENVIRONMENT", environment)
    #   os.environ.setdefault("MODELS_ENVIRONMENT", environment)
    #
    # req_processor:
    #   os.environ["DISABLE_MODELS_CACHE"] = "1"
    #   os.environ.setdefault("MODELS_LLM_REQ_PARSER_MODEL_ENVIRONMENT", environment)
    #   os.environ.setdefault("SERVICES_SKILLS_SERVICE_ENVIRONMENT", environment)
    #
    # candidate_parsing:
    #   (mostly relies on setup_base_env defaults)
    # === END SERVICE-SPECIFIC ===


# ---------------------------------------------------------------------------
# Monkey-patches (applied BEFORE any service-specific HS imports)
# ---------------------------------------------------------------------------

# --- Standard patches (include in every debug skill) ---


def patch_env_config():
    """Patch get_models_path since HSConfiguration Jinja templates don't
    resolve outside deployed environments."""
    import hs_gimme.env_config as env_config

    env_config.get_models_path = lambda manager=True, service_name=None: (
        "/tmp/model_manager"
    )
    print("[OK] Patched get_models_path -> /tmp/model_manager")


def patch_s3_retry():
    """Monkey-patch s3_handler.get_file_from_bucket to retry on streaming
    errors.  Docker under Rosetta (Apple Silicon) frequently drops large S3
    downloads with IncompleteRead / ResponseStreamingError."""
    try:
        from hs_gimme.s3 import s3_handler
    except ImportError:
        print("  [WARN] Could not import s3_handler for retry patch")
        return

    original_get = s3_handler.get_file_from_bucket
    MAX_RETRIES = 3

    def _get_with_retry(*args, **kwargs):
        label = (
            kwargs.get("unique_key")
            or kwargs.get("file_name")
            or (args[0] if args else "?")
        )
        last_err = None
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                return original_get(*args, **kwargs)
            except Exception as e:
                last_err = e
                err_name = type(e).__name__
                if (
                    "Incomplete" in str(e)
                    or "ResponseStreaming" in err_name
                    or "ProtocolError" in str(e)
                ):
                    wait = 2**attempt
                    print(
                        f"  [RETRY] S3 download {label} failed ({err_name}), "
                        f"attempt {attempt}/{MAX_RETRIES}, waiting {wait}s..."
                    )
                    time.sleep(wait)
                else:
                    raise
        raise last_err

    s3_handler.get_file_from_bucket = _get_with_retry
    print("[OK] Patched s3_handler with retry logic (max 3 retries)")


# === SERVICE-SPECIFIC: PATCHES ===
# Add service-specific patches here. Pick from reference.md catalog:
#
# - patch_config_loader()     — if service uses config_loader at import time
# - patch_redis()             — if service uses Redis (profiling, caching)
# - patch_reporter()          — if service uses hs_gimme REPORTER (DataDog)
# - patch_profiling()         — if service uses @profile decorator
# - patch_sagemaker_endpoint_names() — if service uses SageMaker models
# - patch_education_brain_resources() — application_service only
# - patch_client_settings()   — if service imports hs_gimme.constants.clients
#
# Example (config_loader):
#
# def patch_config_loader():
#     os.environ.setdefault("HS_CONFIGURATION_FOLDER", "/opt/HSConfiguration")
#     try:
#         import config_loader
#         if config_loader.HS_CONFIG is None:
#             try:
#                 config_loader.load_all_yamls()
#                 print("[OK] Loaded HSConfiguration YAML files")
#             except Exception as e:
#                 config_loader.HS_CONFIG = {"default": {}}
#                 print(f"[WARN] Could not load YAMLs ({e})")
#         else:
#             print("[OK] config_loader.HS_CONFIG already initialised")
#     except Exception as e:
#         print(f"[WARN] Could not import config_loader: {e}")
# === END SERVICE-SPECIFIC ===


# ---------------------------------------------------------------------------
# Debug logging (structured JSON logs to disk)
# ---------------------------------------------------------------------------


def _init_debug_logger(debug_logs_dir):
    """Import and initialise the LocalDebugLogger (mounted into /home/app/)."""
    sys.path.insert(0, "/home/app")
    from local_debug_logger import LocalDebugLogger

    # === SERVICE-SPECIFIC: SERVICE_NAME ===
    return LocalDebugLogger("SERVICE_NAME", output_dir=debug_logs_dir)


# === SERVICE-SPECIFIC: DEBUG LOGGING HOOKS ===
# Wrap pipeline classes to log intermediate inputs/outputs. Pattern:
#
# def patch_debug_logging(logger):
#     original_method = SomeClass.some_method
#     def patched(self, *args, **kwargs):
#         logger.log_step("step_name_input", {"key": "value"})
#         t0 = time.time()
#         result = original_method(self, *args, **kwargs)
#         elapsed = time.time() - t0
#         logger.log_step("step_name_result", {
#             "elapsed_seconds": round(elapsed, 3),
#             "result": result,
#         })
#         logger.log_raw_output("step_name", str(result))
#         return result
#     SomeClass.some_method = patched
#
# For methods decorated with @functools.wraps, unwrap first:
#     original = SomeClass.method
#     if hasattr(original, "__wrapped__"):
#         original = original.__wrapped__
# === END SERVICE-SPECIFIC ===


# ---------------------------------------------------------------------------
# MongoDB entity lookup
# ---------------------------------------------------------------------------


def find_entity(db, entity_id, collection_name):
    """Find an entity by _id using multiple strategies.

    Tries: exact _id, ObjectId, prefix regex.
    Returns (document, match_method) or (None, None).
    """
    coll = db[collection_name]

    doc = coll.find_one({"_id": entity_id})
    if doc:
        return doc, "_id (exact)"

    from bson import ObjectId

    try:
        doc = coll.find_one({"_id": ObjectId(entity_id)})
        if doc:
            return doc, "ObjectId"
    except Exception:
        pass

    # === SERVICE-SPECIFIC: ALTERNATE LOOKUP FIELDS ===
    # Add service-specific lookup strategies. Examples:
    #
    # req_processor looks up by external_id:
    #   doc = coll.find_one({"external_id": entity_id})
    #   if doc:
    #       return doc, "external_id"
    # === END SERVICE-SPECIFIC ===

    try:
        pattern = re_module.compile(
            f"^{re_module.escape(entity_id)}", re_module.IGNORECASE
        )
        doc = coll.find_one({"_id": pattern})
        if doc:
            return doc, "prefix regex"
    except Exception:
        pass

    return None, None


# ---------------------------------------------------------------------------
# Display helpers
# ---------------------------------------------------------------------------

# === SERVICE-SPECIFIC: PRINT_SUMMARY ===
# def print_entity_summary(entity, label=""):
#     """Print a human-readable summary of the entity."""
#     print(f"\n  Entity ID: {entity.get('_id')}")
#     print(f"  Key field: {entity.get('some_field')}")
#     # ... add fields relevant to this service
# === END SERVICE-SPECIFIC ===


# === SERVICE-SPECIFIC: PRINT_DIFF ===
# def print_diff(before, after):
#     """Print before/after comparison of key fields."""
#     def _diff(field, old_val, new_val, fmt=str):
#         changed = old_val != new_val
#         marker = "(CHANGED)" if changed else "(same)"
#         print(f"  {field:30s}: {fmt(old_val)} -> {fmt(new_val)} {marker}")
#
#     _diff("field_name",
#           before.get("field_name"), after.get("field_name"))
#     # ... add fields relevant to this service
# === END SERVICE-SPECIFIC ===


# ---------------------------------------------------------------------------
# User script runner
# ---------------------------------------------------------------------------


def run_user_script(script_path, init_globals):
    """Run a user-provided script within the bootstrap context.

    The script receives these globals:
        db, entity, args, debug_logger, environment, cell
    """
    print(f"\n[INFO] Running user script: {script_path}")
    if not os.path.exists(script_path):
        print(f"[ERROR] Script not found: {script_path}")
        sys.exit(1)
    runpy.run_path(script_path, init_globals=init_globals, run_name="__main__")


# ---------------------------------------------------------------------------
# Argparse
# ---------------------------------------------------------------------------


def parse_args():
    parser = argparse.ArgumentParser(
        # === SERVICE-SPECIFIC: DESCRIPTION ===
        description="Debug SERVICE_DISPLAY_NAME for a specific ENTITY_DISPLAY_NAME"
    )
    # --- Required ---
    parser.add_argument("--account-id", required=True)
    # === SERVICE-SPECIFIC: ENTITY_ID_ARG ===
    parser.add_argument(
        "--entity-id",
        required=True,
        help="Entity _id to debug (supports exact, ObjectId, prefix)",
    )
    # --- Standard ---
    parser.add_argument("--environment", required=True)
    parser.add_argument("--cell", required=True)
    parser.add_argument(
        "--host",
        default=None,
        help="Deprecated/ignored. Connection targets the local seeded Mongo "
        "(LOCAL_MONGO_URI / host.docker.internal).",
    )
    parser.add_argument(
        "--username",
        default=None,
        help="Deprecated/ignored. The local seeded Mongo has no auth.",
    )
    parser.add_argument(
        "--collection", default="COLLECTION_NAME", help="MongoDB collection name"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and display entity without processing",
    )
    parser.add_argument(
        "--save-output", default=None, help="Save result to a JSON file"
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Enable DEBUG logging"
    )
    parser.add_argument(
        "--run-script",
        default=None,
        help="Run a supplemental user script instead of the main pipeline",
    )

    # === SERVICE-SPECIFIC: ARGPARSE_EXTRA ===
    # Add service-specific flags. Examples:
    #   parser.add_argument("--skip-enrichment", action="store_true")
    #   parser.add_argument("--enricher", default=None, help="Run single enricher")
    #   parser.add_argument("--entity-type", choices=["application", "crm_candidate"])
    # === END SERVICE-SPECIFIC ===

    # --- Debug logging ---
    parser.add_argument(
        "--no-debug-logs",
        action="store_true",
        help="Disable step-by-step debug logging to disk",
    )
    parser.add_argument(
        "--debug-logs-dir",
        default="/tmp/hs_debug_logs",
        help="Directory for debug log files (default: /tmp/hs_debug_logs)",
    )
    return parser.parse_args()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    args = parse_args()

    # --- Debug logger ---
    debug_logger = None
    if not args.no_debug_logs:
        try:
            debug_logger = _init_debug_logger(args.debug_logs_dir)
            print(f"[OK] Debug logging enabled -> {args.debug_logs_dir}")
        except Exception as e:
            print(f"[WARN] Could not init debug logger: {e}")

    # --- Password (local seeded mongo has no auth) ---
    password = os.environ.get("DEBUG_MONGO_PASSWORD", "")

    # --- Resolve connection target (local seeded mongo) ---
    host, username = resolve_credentials(
        args.environment,
        args.cell,
        password,
        username_override=args.username or os.environ.get("DEBUG_MONGO_USERNAME"),
        host_override=args.host,
    )

    # =======================================================================
    # Phase 1: Set env vars BEFORE HS imports
    # =======================================================================
    print("\n" + "=" * 60)
    print("Phase 1: Setting environment variables")
    print("=" * 60)
    setup_env(args.environment, args.cell, password, username, host)
    print(f"[OK] Env vars set for {args.environment}/{args.cell}")

    # =======================================================================
    # Phase 2: Apply monkey-patches BEFORE importing HS modules
    # =======================================================================
    print("\n" + "=" * 60)
    print("Phase 2: Applying patches")
    print("=" * 60)

    # === SERVICE-SPECIFIC: PATCH ORDER ===
    # Call patches in the right order. Standard ones first, then service-specific.
    # patch_config_loader()    # if needed
    # patch_redis()            # if needed
    # patch_reporter()         # if needed
    # patch_profiling()        # if needed
    patch_env_config()
    # patch_sagemaker_endpoint_names()  # if needed
    patch_s3_retry()
    if debug_logger:
        pass  # patch_debug_logging(debug_logger)  # uncomment when implemented
    # === END SERVICE-SPECIFIC ===

    # =======================================================================
    # Phase 3: Connect to MongoDB
    # =======================================================================
    print("\n" + "=" * 60)
    print("Phase 3: Connecting to MongoDB")
    print("=" * 60)

    db_name = f"{args.account_id}_{args.environment}"
    # Choose one connection pattern:
    # Option A: Single DB (simpler — used by candidate_parsing, req_processor)
    db = connect_mongo_db(host, username, password, db_name)
    # Option B: Multi-DB client (used by application_service)
    # client = connect_mongo_client(host, username, password)
    # db = client[db_name]
    # Redirect HS internal Mongo client factories to the local seeded instance,
    # so service code that builds its own client during processing also hits local.
    patch_hs_mongo_to_local()

    # =======================================================================
    # Phase 4: Fetch entity
    # =======================================================================
    print("\n" + "=" * 60)
    print(f"Phase 4: Fetching entity {args.entity_id}")
    print("=" * 60)

    entity, method = find_entity(db, args.entity_id, args.collection)
    if not entity:
        print(
            f"[ERROR] Entity '{args.entity_id}' not found in {db_name}.{args.collection}"
        )
        sys.exit(1)
    actual_id = entity.get("_id")
    if method != "_id (exact)":
        print(f"  Found via {method}: actual _id = {actual_id}")
    print(f"[OK] Found entity: {actual_id}")

    if debug_logger:
        debug_logger.log_step(
            "entity_fetched",
            {
                "entity_id": str(actual_id),
                "account_id": args.account_id,
                "environment": args.environment,
                "cell": args.cell,
                "found_via": method,
            },
        )

    # === SERVICE-SPECIFIC: FETCH RELATED ENTITIES ===
    # Fetch related data (requisition, account settings, etc.)
    # Example:
    #   req = find_requisition(db, application.get("req_id"))
    #   account_settings = find_account_settings(client, args.account_id, args.environment)
    # === END SERVICE-SPECIFIC ===

    # --- Show current state ---
    print("\n" + "=" * 60)
    print("BEFORE processing")
    print("=" * 60)
    # === SERVICE-SPECIFIC: PRINT_SUMMARY ===
    # print_entity_summary(entity, "Current state")
    print(f"  Entity ID: {actual_id}")
    print(f"  Keys: {list(entity.keys())[:15]}...")
    # === END SERVICE-SPECIFIC ===

    if debug_logger:
        debug_logger.log_step("before_state", {"entity": entity})

    # --- Dry run ---
    if args.dry_run:
        print("\n[DRY RUN] Skipping processing.")
        print(json.dumps(entity, indent=2, default=json_serializer))
        if args.save_output:
            with open(args.save_output, "w") as f:
                json.dump(entity, f, indent=2, default=json_serializer)
            print(f"[OK] Saved to {args.save_output}")
        if debug_logger:
            debug_logger.finalize()
        return

    # --- User script mode ---
    if args.run_script:
        script_path = os.path.join("/home/app", args.run_script)
        if not os.path.exists(script_path):
            script_path = args.run_script
        run_user_script(
            script_path,
            {
                "db": db,
                "entity": entity,
                "args": args,
                "debug_logger": debug_logger,
                "environment": args.environment,
                "cell": args.cell,
                "password": password,
                "json_serializer": json_serializer,
            },
        )
        if debug_logger:
            debug_logger.finalize()
        return

    # =======================================================================
    # Phase 5: Build pipeline
    # =======================================================================
    print("\n" + "=" * 60)
    print("Phase 5: Building processing pipeline")
    print("=" * 60)

    # === SERVICE-SPECIFIC: BUILD_PIPELINE ===
    # Import the service's factory/constructor and build the processor.
    # Always bind LoggingService first:
    #
    # from hs_gimme.logging_service.logging_service import LoggingService
    # logging_service = LoggingService().bind(
    #     account_id=args.account_id,
    #     entity_id=str(actual_id),
    #     debug_mode=True,
    # )
    #
    # Then build via factory:
    #   from some_module import SomeFactory
    #   processor = SomeFactory.build(environment=args.environment, ...)
    #
    # print("[OK] Pipeline ready")
    # === END SERVICE-SPECIFIC ===

    # =======================================================================
    # Phase 6: Run pipeline
    # =======================================================================
    print("\n" + "=" * 60)
    print("Phase 6: Running pipeline")
    print("=" * 60)

    try:
        entity_copy = deepcopy(entity)
        t0 = time.time()

        # === SERVICE-SPECIFIC: RUN_PIPELINE ===
        # result = processor.process(entity_copy, ...)
        result = entity_copy  # Replace with actual pipeline call
        # === END SERVICE-SPECIFIC ===

        elapsed = time.time() - t0
        print(f"\n[OK] Processing completed in {elapsed:.1f}s")

    except Exception as e:
        print(f"\n[ERROR] Processing failed: {type(e).__name__}: {e}")
        import traceback

        traceback.print_exc()
        if debug_logger:
            debug_logger.log_step(
                "pipeline_error",
                {
                    "error_type": type(e).__name__,
                    "error_message": str(e),
                },
            )
            debug_logger.finalize()
        sys.exit(1)

    # =======================================================================
    # Results
    # =======================================================================
    print("\n" + "=" * 60)
    print("AFTER processing")
    print("=" * 60)
    # === SERVICE-SPECIFIC: PRINT_SUMMARY ===
    # print_entity_summary(result, "Processed state")
    print(f"  Entity ID: {result.get('_id')}")
    # === END SERVICE-SPECIFIC ===

    # --- Diff ---
    print("\n" + "=" * 60)
    print("Diff Summary")
    print("=" * 60)
    # === SERVICE-SPECIFIC: PRINT_DIFF ===
    # print_diff(entity, result)
    # === END SERVICE-SPECIFIC ===

    # --- Save ---
    if args.save_output:
        with open(args.save_output, "w") as f:
            json.dump(result, f, indent=2, default=json_serializer)
        print(f"\n[OK] Saved to {args.save_output}")

    # --- Full result ---
    print("\n" + "=" * 60)
    print("Full result (JSON)")
    print("=" * 60)
    print(json.dumps(result, indent=2, default=json_serializer))

    # --- Finalize debug logs ---
    if debug_logger:
        debug_logger.log_step("final_output", {"entity": result})
        debug_logger.finalize()


if __name__ == "__main__":
    main()
