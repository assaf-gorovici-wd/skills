#!/usr/bin/env python3
"""
Debug an Application through the application_service enrichment pipeline.

Connects to a local MongoDB seeded from a mongodb-data-sync export (no Atlas),
fetches the Application (+ optionally a Requisition and Account Settings),
and runs the ApplicationProcessor enrichment pipeline.

Designed to run INSIDE the application-service Docker container where all
HiredScore dependencies are available.

Usage (inside container):
    python /home/app/debug_application_service.py \
        --account-id arizona_wd \
        --application-id ACNATCI-4876908-S1866476 \
        --environment production \
        --cell 0000
"""

import argparse
import json
import logging
import os
import re as re_module
import sys
import time
import traceback
from copy import deepcopy
from datetime import datetime
from itertools import chain

from aws_context import apply_runtime_aws_context, patch_sagemaker_endpoint_names
from datasync_fetch import (
    connect_mongo_client as connect_mongo,
    patch_hs_mongo_to_local,
    require_database,
    resolve_credentials,
    setup_base_env,
)

# ---------------------------------------------------------------------------
# Set env vars that HS modules read at import time
# ---------------------------------------------------------------------------


def setup_env(environment, cell, password, username, host):
    apply_runtime_aws_context(environment, cell)
    setup_base_env(environment, cell, host, username, password)
    # Disable enricher cache (DynamoDB not available locally)
    os.environ["HS_ENRICHER_CACHE_MGR_ENABLED"] = "0"
    # Set services/models environment for HS modules
    os.environ.setdefault("MONGO_ENVIRONMENT", environment)
    os.environ.setdefault("SERVICES_ENVIRONMENT", environment)
    os.environ.setdefault("MODELS_ENVIRONMENT", environment)


# ---------------------------------------------------------------------------
# Monkey-patches (applied BEFORE any hs_application_processor imports)
# ---------------------------------------------------------------------------


def patch_config_loader():
    """Pre-initialize HSConfiguration config_loader.

    Many hs_gimme modules trigger config_loader at import time
    (e.g. LoggingService -> hs_config("log_level")).  Outside a real
    deployment the YAML files may not load cleanly, so we fall back to
    a minimal in-memory config.
    """
    os.environ.setdefault("HS_CONFIGURATION_FOLDER", "/opt/HSConfiguration")
    try:
        import config_loader

        if config_loader.HS_CONFIG is None:
            try:
                config_loader.load_all_yamls()
                print("[OK] Loaded HSConfiguration YAML files")
            except Exception as e:
                config_loader.HS_CONFIG = {"default": {}}
                print(
                    f"[WARN] Could not load HSConfiguration YAMLs ({type(e).__name__}: {e})"
                )
                print("[OK] Set minimal config_loader.HS_CONFIG")
        else:
            print("[OK] config_loader.HS_CONFIG already initialised")
    except Exception as e:
        print(f"[WARN] Could not import config_loader: {e}")


def patch_redis():
    """Patch Redis connection to return None (profiling not needed for debugging)."""
    import hs_gimme.db_facade.db_facade_factory as db_factory

    db_factory.get_redis_connection = lambda **kwargs: None
    print("[OK] Patched get_redis_connection -> None (profiling disabled)")


def patch_reporter():
    """Patch REPORTER to be a no-op so metrics don't fail outside the cluster."""
    try:
        import hs_gimme.hs_reporter.reporter_factory as rf

        class NoOpReporter:
            def duration(self, **kwargs):
                def decorator(func):
                    return func

                return decorator

            def timing_with_start_time(self, *a, **kw):
                pass

            def increment(self, *a, **kw):
                pass

            def gauge(self, *a, **kw):
                pass

            def __getattr__(self, name):
                return lambda *a, **kw: None

        rf.REPORTER = NoOpReporter()
        print("[OK] Patched REPORTER -> no-op")
    except Exception as e:
        print(f"[WARN] Could not patch REPORTER: {e}")


def patch_profiling():
    """Patch the @profile decorator to be a pass-through."""
    try:
        import hs_gimme.profiling.profiling as prof_mod

        def noop_profile(**kwargs):
            def decorator(func):
                return func

            return decorator

        prof_mod.profile = noop_profile
        print("[OK] Patched @profile -> pass-through")
    except Exception as e:
        print(f"[WARN] Could not patch profiling: {e}")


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


def patch_education_brain_resources():
    """Stub education_details and education_disambiguation from S3.

    When running locally, the debug container typically cannot access
    hs-brain-resources on S3. Without this patch, processor build fails with:
      KeyError: ('No brain resource file found in s3 for the given name and key',
                 'education_details/general.pickle')

    We replace create_education_details and create_education_disambiguation
    with implementations that return valid but empty stubs, so the enrichment
    pipeline can run. Education enrichment will be a no-op, but other enrichers
    (e.g. is_rehire, company_enrichment) work normally.
    """
    from collections import defaultdict

    try:
        from hs_application_processor.enrichers.internal.samurai_json import (
            education_data_injector,
        )
        from hs_application_processor.enrichers.internal.samurai_json.education.education_details import (
            EducationDetails,
        )
        from hs_application_processor.enrichers.internal.samurai_json.education.education_disambiguation import (
            EducationDisambiguation,
        )
    except ImportError as e:
        print(f"[WARN] Could not patch education brain resources: {e}")
        return

    # Empty but valid structures for EducationDetails and EducationDisambiguation
    _stub_education_details_data = {}
    _stub_education_disambiguation_data = {
        "index": defaultdict(list),
        "alias_to_name": {},
    }

    def _stub_create_education_details():
        return EducationDetails(institution_details_data=_stub_education_details_data)

    def _stub_create_education_disambiguation(translate_api=None):
        return EducationDisambiguation(
            _stub_education_disambiguation_data,
            translate_api=translate_api,
        )

    education_data_injector.create_education_details = _stub_create_education_details
    education_data_injector.create_education_disambiguation = (
        _stub_create_education_disambiguation
    )
    print("[OK] Patched education brain resources -> stub (S3 bypassed)")


# ---------------------------------------------------------------------------
# Debug logging monkey-patches (write step-by-step logs to disk)
# ---------------------------------------------------------------------------


def _init_debug_logger(debug_logs_dir):
    """Import and initialise the LocalDebugLogger (mounted into /home/app/)."""
    sys.path.insert(0, "/home/app")
    from local_debug_logger import LocalDebugLogger

    return LocalDebugLogger("application_service", output_dir=debug_logs_dir)


def patch_debug_logging(logger):
    """Monkey-patch enrichment pipeline classes to log intermediate results.

    Applied AFTER HS imports are available, BEFORE the pipeline runs.
    """
    _patch_base_enricher(logger)
    _patch_topology_enrichment(logger)
    _patch_security_clearance(logger)
    _patch_application_processor(logger)
    print("[OK] Patched pipeline classes for debug logging")


def _patch_base_enricher(logger):
    """Intercept every enricher's enrich_application to log inputs/outputs."""
    try:
        from hs_application_processor.topology.base_enricher import BaseEnricher
    except ImportError:
        print("  [WARN] Could not import BaseEnricher for debug logging")
        return

    original_enrich = BaseEnricher.enrich_application

    def patched_enrich_application(self, account_settings, application, req):
        try:
            name = self.get_name()
        except Exception:
            name = self.__class__.__name__
        cls = self.__class__.__name__

        # Log prepare_data (best-effort, don't break if it fails)
        try:
            prepared = self.prepare_data(deepcopy(application))
            logger.log_step(
                f"enricher_{name}_prepare_data",
                {
                    "enricher": name,
                    "class": cls,
                    "prepared_data": prepared,
                },
                summary=f"enricher={name}",
            )
        except Exception as e:
            logger.log_step(
                f"enricher_{name}_prepare_data",
                {
                    "enricher": name,
                    "class": cls,
                    "error": f"{type(e).__name__}: {e}",
                },
                summary=f"enricher={name} (prepare_data failed)",
            )

        # Run the original enricher
        t0 = time.time()
        error_info = None
        try:
            result = original_enrich(self, account_settings, application, req)
        except Exception as e:
            elapsed = time.time() - t0
            error_info = {"type": type(e).__name__, "message": str(e)}
            logger.log_step(
                f"enricher_{name}_error",
                {
                    "enricher": name,
                    "class": cls,
                    "elapsed_seconds": round(elapsed, 3),
                    "error": error_info,
                },
                summary=f"enricher={name} FAILED in {elapsed:.3f}s",
            )
            raise
        elapsed = time.time() - t0

        logger.log_step(
            f"enricher_{name}_result",
            {
                "enricher": name,
                "class": cls,
                "elapsed_seconds": round(elapsed, 3),
                "result": result,
            },
            summary=f"enricher={name}, elapsed={elapsed:.3f}s",
        )
        return result

    BaseEnricher.enrich_application = patched_enrich_application
    print("  [PATCHED] BaseEnricher.enrich_application (all enrichers)")


def _patch_topology_enrichment(logger):
    """Intercept TopologyEnrichment to log which category and enrichers run."""
    try:
        from hs_application_processor.topology.enrichment import TopologyEnrichment
    except ImportError:
        print("  [WARN] Could not import TopologyEnrichment for debug logging")
        return

    original_enrich = TopologyEnrichment.enrich_application

    def patched_enrich(self, *, context, category, account_settings, application, req):
        # Log which enrichers are selected for this category
        enricher_names = []
        try:
            enrichers = self._enrichers_by_category.get(category, [])
            for e in enrichers:
                try:
                    enricher_names.append(e.get_name())
                except Exception:
                    enricher_names.append(e.__class__.__name__)
        except Exception:
            pass

        logger.log_step(
            f"topology_{category}_start",
            {
                "category": str(category),
                "enricher_count": len(enricher_names),
                "enrichers": enricher_names,
            },
            summary=f"category={category}, enrichers={len(enricher_names)}",
        )

        t0 = time.time()
        result = original_enrich(
            self,
            context=context,
            category=category,
            account_settings=account_settings,
            application=application,
            req=req,
        )
        elapsed = time.time() - t0

        logger.log_step(
            f"topology_{category}_done",
            {
                "category": str(category),
                "elapsed_seconds": round(elapsed, 3),
            },
            summary=f"category={category}, elapsed={elapsed:.1f}s",
        )
        return result

    TopologyEnrichment.enrich_application = patched_enrich
    print("  [PATCHED] TopologyEnrichment.enrich_application (DAG execution)")


def _patch_security_clearance(logger):
    """Intercept security clearance model predictions."""
    try:
        from hs_application_processor.enrichers.internal.samurai_json.security_clearance.security_clearance_model_logic import (
            SecurityClearanceModelLogic,
        )
    except ImportError:
        print("  [WARN] Could not import SecurityClearanceModelLogic for debug logging")
        return

    original_get = SecurityClearanceModelLogic.get_security_clearances

    def patched_get(self, resume_as_text):
        logger.log_step(
            "security_clearance_input",
            {
                "resume_text_length": len(resume_as_text) if resume_as_text else 0,
                "resume_text_preview": resume_as_text[:500] if resume_as_text else None,
            },
        )
        result = original_get(self, resume_as_text)
        logger.log_step(
            "security_clearance_prediction",
            {
                "result": result,
                "clearances_found": len(result) if isinstance(result, list) else None,
            },
            summary=f"clearances_found={len(result) if isinstance(result, list) else '?'}",
        )
        return result

    SecurityClearanceModelLogic.get_security_clearances = patched_get
    print("  [PATCHED] SecurityClearanceModelLogic.get_security_clearances")


def _patch_application_processor(logger):
    """Intercept ApplicationProcessor.process to log final output."""
    try:
        from hs_application_processor.application_processor import ApplicationProcessor
    except ImportError:
        print("  [WARN] Could not import ApplicationProcessor for debug logging")
        return

    original_process = ApplicationProcessor.process

    def patched_process(
        self, application, req, account_settings, process_log=None, context=None
    ):
        logger.log_step(
            "processor_start",
            {
                "application_id": application.get("_id") if application else None,
                "has_req": req is not None,
                "entity_type": "application",
            },
        )
        if context is None:
            from hs_application_processor.topology.context import Context

            context = Context()
        t0 = time.time()
        result = original_process(
            self,
            application,
            req,
            account_settings,
            process_log=process_log,
            context=context,
        )
        elapsed = time.time() - t0
        logger.log_step(
            "processor_done",
            {
                "elapsed_seconds": round(elapsed, 3),
                "changed_fields": _get_changed_fields(application, result),
            },
            summary=f"elapsed={elapsed:.1f}s",
        )
        return result

    ApplicationProcessor.process = patched_process
    print("  [PATCHED] ApplicationProcessor.process (final output)")


def _get_changed_fields(before, after):
    """Return list of top-level fields that changed."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return []
    changed = []
    all_keys = set(before.keys()) | set(after.keys())
    for key in sorted(all_keys):
        try:
            if before.get(key) != after.get(key):
                changed.append(key)
        except Exception:
            changed.append(key)
    return changed


# ---------------------------------------------------------------------------
# Verbose logging (no application-service code changes required)
# ---------------------------------------------------------------------------


def enable_verbose_logging():
    """Increase service verbosity to DEBUG without changing application-service code.

    Works by:
    1. Setting stdlib root logger to DEBUG (captures all HS module logs)
    2. Patching config_loader so hs_config("log_level") returns "debug"
    3. Configuring structlog (used by LoggingService) for human-readable output
    """
    # stdlib
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s %(levelname)-7s %(name)s  %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger().setLevel(logging.DEBUG)
    # Suppress overly chatty libraries
    for noisy in (
        "urllib3",
        "botocore",
        "boto3",
        "s]3transfer",
        "elasticsearch",
        "pymongo",
        "parso",
        "asyncio",
    ):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    # Patch config_loader
    try:
        import config_loader

        if config_loader.HS_CONFIG and "default" in config_loader.HS_CONFIG:
            config_loader.HS_CONFIG["default"]["log_level"] = "DEBUG"
    except Exception:
        pass

    print("[OK] Verbose mode: log level set to DEBUG")


# ---------------------------------------------------------------------------
# Enricher isolation helpers
# ---------------------------------------------------------------------------


def _get_all_enrichers(processor):
    """Return a flat list of (category_name, enricher) tuples."""
    categories = [
        ("candidate", processor.candidate_related_enrichers),
        ("application", processor.application_related_enrichers),
        ("crm_candidate", processor.crm_candidate_enrichers),
        ("employee", processor.employee_enrichers),
    ]
    result = []
    for cat_name, enrichers in categories:
        for enricher in enrichers:
            # Some enrichers are composite; expand inner enrichers
            for inner in enricher.get_enrichers():
                result.append((cat_name, inner, enricher))
    return result


def list_all_enrichers(processor):
    """Print every enricher grouped by category with prerequisites."""
    categories = [
        ("candidate", processor.candidate_related_enrichers),
        ("application", processor.application_related_enrichers),
        ("crm_candidate", processor.crm_candidate_enrichers),
        ("employee", processor.employee_enrichers),
    ]
    for cat_name, enrichers in categories:
        print(f"\n  [{cat_name}]")
        for enricher in enrichers:
            try:
                prereqs = [str(p) for p in enricher.get_prerequisites()]
            except Exception:
                prereqs = ["?"]
            try:
                name = enricher.get_name()
            except Exception:
                name = "?"
            cls = enricher.__class__.__name__
            print(f"    {name:<45s} class={cls}  prereqs={prereqs}")


def find_enricher_by_name(processor, query):
    """Find an enricher by name, class name, or partial match.

    Returns (category_name, enricher) or (None, None).
    """
    all_enrichers = _get_all_enrichers(processor)
    q = query.lower().replace("-", "_")

    # Exact match on name or class name
    for cat, enricher, _parent in all_enrichers:
        try:
            name = enricher.get_name().lower()
        except Exception:
            name = ""
        cls = enricher.__class__.__name__.lower()
        if q == name or q == cls:
            return cat, enricher

    # Partial / substring match
    for cat, enricher, _parent in all_enrichers:
        try:
            name = enricher.get_name().lower()
        except Exception:
            name = ""
        cls = enricher.__class__.__name__.lower()
        if q in name or q in cls:
            return cat, enricher

    return None, None


def run_single_enricher(enricher, account_settings, application, req, verbose=False):
    """Run one enricher in isolation with detailed step-by-step output."""
    try:
        name = enricher.get_name()
    except Exception:
        name = "?"
    cls_name = enricher.__class__.__name__

    print(f"  Enricher:      {name}")
    print(f"  Class:         {cls_name}")
    try:
        print(f"  Type:          {enricher._get_type()}")
        prereqs = enricher.get_prerequisites()
        print(f"  Prerequisites: {[str(p) for p in prereqs]}")
    except Exception:
        pass

    # --- Step 1: prepare_data ---
    print(f"\n  {'─' * 54}")
    print("  Step 1: prepare_data()")
    print(f"  {'─' * 54}")
    app_for_prepare = deepcopy(application)
    try:
        prepared = enricher.prepare_data(app_for_prepare)
        if isinstance(prepared, dict):
            _print_nested_summary(prepared, indent=4)
        else:
            print(f"    (returned {type(prepared).__name__})")
    except Exception as e:
        print(f"    [ERROR] {type(e).__name__}: {e}")

    # --- Step 2: _enrich ---
    print(f"\n  {'─' * 54}")
    print("  Step 2: _enrich()  (via enrich_application)")
    print(f"  {'─' * 54}")
    app_copy = deepcopy(application)
    t0 = time.time()
    try:
        enrich_result = enricher.enrich_application(account_settings, app_copy, req)
        elapsed = time.time() - t0
        print(f"    [OK] Completed in {elapsed:.3f}s")
    except Exception as e:
        elapsed = time.time() - t0
        print(f"    [ERROR] Failed in {elapsed:.3f}s: {type(e).__name__}: {e}")
        traceback.print_exc()
        enrich_result = None

    # --- Step 3: _update_result ---
    print(f"\n  {'─' * 54}")
    print("  Step 3: update_result()")
    print(f"  {'─' * 54}")
    app_merged = deepcopy(application)
    try:
        enricher.update_result(app_merged, enrich_result)
        print("    [OK] Results merged into application")
    except Exception as e:
        print(f"    [ERROR] {type(e).__name__}: {e}")
        app_merged = app_copy  # fall back to the in-place modified copy

    # --- Diff ---
    print(f"\n  {'─' * 54}")
    print("  Changes produced by this enricher")
    print(f"  {'─' * 54}")
    print_enrichment_diff(application, app_merged)

    return app_merged


def wrap_enrichers_verbose(processor):
    """Monkey-patch every enricher's enrich_application to print timing and
    status for each enricher during a full pipeline run.  No application-service
    code is modified — the wrapper is applied at runtime inside the debug script.
    """
    all_enrichers = list(
        chain(
            processor.candidate_related_enrichers,
            processor.application_related_enrichers,
            processor.crm_candidate_enrichers,
            processor.employee_enrichers,
        )
    )
    for enricher in all_enrichers:
        _wrap_one_enricher(enricher)
    print(f"[OK] Wrapped {len(all_enrichers)} enrichers with verbose tracing")


def _wrap_one_enricher(enricher):
    original_enrich = enricher.enrich_application
    try:
        name = enricher.get_name()
    except Exception:
        name = enricher.__class__.__name__
    cls = enricher.__class__.__name__

    def wrapper(account_settings, application, req):
        print(f"\n  {'─' * 54}")
        print(f"  [ENRICHER] {name} ({cls})")
        t0 = time.time()
        try:
            result = original_enrich(account_settings, application, req)
            elapsed = time.time() - t0
            print(f"  [OK] {name} completed in {elapsed:.3f}s")
            return result
        except Exception as e:
            elapsed = time.time() - t0
            print(
                f"  [ERROR] {name} failed in {elapsed:.3f}s — {type(e).__name__}: {e}"
            )
            raise

    enricher.enrich_application = wrapper


def _print_nested_summary(d, indent=4, max_depth=3, _depth=0):
    """Print a concise summary of a nested dict/list structure."""
    prefix = " " * indent
    if _depth >= max_depth:
        print(f"{prefix}...")
        return
    if isinstance(d, dict):
        for k, v in d.items():
            if isinstance(v, dict):
                print(f"{prefix}{k}: (dict with {len(v)} keys)")
                _print_nested_summary(v, indent + 2, max_depth, _depth + 1)
            elif isinstance(v, list):
                print(f"{prefix}{k}: (list of {len(v)} items)")
                for i, item in enumerate(v[:2]):
                    if isinstance(item, dict):
                        summary_fields = {fk: fv for fk, fv in list(item.items())[:4]}
                        print(f"{prefix}  [{i}] {summary_fields}")
                    else:
                        print(f"{prefix}  [{i}] {str(item)[:120]}")
                if len(v) > 2:
                    print(f"{prefix}  ... and {len(v) - 2} more")
            elif isinstance(v, str) and len(v) > 120:
                print(f"{prefix}{k}: '{v[:120]}...'")
            else:
                print(f"{prefix}{k}: {v}")
    elif isinstance(d, list):
        print(f"{prefix}(list of {len(d)} items)")
    else:
        print(f"{prefix}{d}")


# ---------------------------------------------------------------------------
# Data fetching
# ---------------------------------------------------------------------------


def find_application(db, app_id):
    """Find an application using multiple search strategies."""
    collection = db["application"]
    # Strategy 1: exact _id
    app = collection.find_one({"_id": app_id})
    if app:
        return app, "_id (exact)"
    # Strategy 2: ObjectId
    try:
        from bson import ObjectId

        app = collection.find_one({"_id": ObjectId(app_id)})
        if app:
            return app, "_id (ObjectId)"
    except Exception:
        pass
    # Strategy 3: prefix regex
    app = collection.find_one(
        {"_id": re_module.compile(f"^{re_module.escape(app_id)}")}
    )
    if app:
        return app, "_id (prefix)"
    return None, None


def find_requisition(db, req_id):
    """Find a requisition by _id."""
    collection = db["requisition"]
    req = collection.find_one({"_id": req_id})
    if req:
        return req, "_id (exact)"
    try:
        from bson import ObjectId

        req = collection.find_one({"_id": ObjectId(req_id)})
        if req:
            return req, "_id (ObjectId)"
    except Exception:
        pass
    req = collection.find_one(
        {"_id": re_module.compile(f"^{re_module.escape(req_id)}")}
    )
    if req:
        return req, "_id (prefix)"
    return None, None


def find_account_settings(client, account_id, environment):
    """Load account settings, trying HSAccountSettings YAMLs first, then MongoDB.

    The canonical source for account settings is the HSAccountSettings repo
    (YAML files loaded by ``hs_gimme.account_settings_manager``).  MongoDB is
    used only as a secondary fallback.
    """
    # 1) Primary: HSAccountSettings YAML hierarchy
    try:
        from hs_gimme.account_settings_manager import get_account_settings

        settings = get_account_settings(account_id, environment=environment)
        if settings:
            print("  Loaded account_settings from HSAccountSettings YAMLs")
            # Ensure _id is present (some consumers rely on it)
            if "_id" not in settings:
                settings["_id"] = account_id
            return settings
    except Exception as e:
        print(f"  [WARN] HSAccountSettings YAML load failed: {e}")

    # 2) Fallback: MongoDB
    search_patterns = [
        (f"shared_{environment}", "account_settings", {"_id": account_id}),
        (f"shared_{environment}", "accounts", {"_id": account_id}),
        (f"{account_id}_{environment}", "account_settings", {"_id": account_id}),
    ]
    for db_name, coll_name, query in search_patterns:
        try:
            result = client[db_name][coll_name].find_one(query)
            if result:
                print(f"  Found account_settings in {db_name}.{coll_name}")
                return result
        except Exception:
            pass
    return None


# ---------------------------------------------------------------------------
# Display helpers
# ---------------------------------------------------------------------------


def json_serializer(obj):
    if isinstance(obj, datetime):
        return obj.isoformat()
    if hasattr(obj, "__str__"):
        return str(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


def print_samurai_summary(samurai_json, label="samurai_json"):
    if not samurai_json:
        print(f"  {label}: (empty / None)")
        return

    sj = samurai_json
    sources = sj.get("sources", [])
    experience = sj.get("experience", [])
    education = sj.get("education", [])
    contact = sj.get("contact_info", {})

    print(f"  {label}:")
    print(f"    Sources:    {sources}")
    print(f"    Experience: {len(experience)} entries")
    for i, exp in enumerate(experience[:3]):
        title = exp.get("title", "?")
        company = exp.get("company_name", "?")
        print(f"      [{i}] {title} @ {company}")
    if len(experience) > 3:
        print(f"      ... and {len(experience) - 3} more")
    print(f"    Education:  {len(education)} entries")
    for i, edu in enumerate(education[:3]):
        degree = edu.get("degree_name", "?")
        inst = edu.get("institution_name", "?")
        print(f"      [{i}] {degree} @ {inst}")
    if len(education) > 3:
        print(f"      ... and {len(education) - 3} more")
    name = contact.get("name", {}) if contact else {}
    print(
        f"    Name:       {name.get('given_name', '?')} {name.get('family_name', '?')}"
    )
    print(f"    Email:      {contact.get('email', '?') if contact else '?'}")


def print_application_summary(application):
    """Print key fields from the application document."""
    app_id = application.get("_id", "?")
    samurai = application.get("samurai_json")
    ats_samurai = application.get("ats_samurai")

    print(f"  _id:              {app_id}")
    print(f"  Has samurai_json: {bool(samurai)}")
    print(f"  Has ats_samurai:  {bool(ats_samurai)}")

    for field in [
        "status",
        "source",
        "req_id",
        "job_req_id",
        "candidate_id",
        "created_at",
        "updated_at",
        "account_id",
    ]:
        val = application.get(field)
        if val is not None:
            print(f"  {field}: {val}")

    print_samurai_summary(samurai)


def warn_stale_derived_fields(application):
    """Flag denormalized/grading fields (grade_data.*) that hold values their source
    field no longer supports. A re-parse (parse_application) refreshes the source
    (samurai_json.*) but does NOT recompute grade_data; clearing a stale value here
    requires a re-grade (calc_application). See the solve-ticket SOLVER.md
    "source layer vs derived layer" rule (attribution category (d))."""
    samurai = application.get("samurai_json") or {}
    grade_data = application.get("grade_data") or {}

    # (derived grade_data path, label, source samurai_json field)
    checks = [
        (
            ["certification_match_features", "matching_certificates"],
            "grade_data.certification_match_features.matching_certificates",
            "extracted_certifications",
        ),
    ]

    flagged = False
    for path, derived_label, source_field in checks:
        derived = grade_data
        for key in path:
            derived = derived.get(key) if isinstance(derived, dict) else None
        if not derived:
            continue
        source_vals = {str(v).lower() for v in (samurai.get(source_field) or [])}
        stale = [v for v in derived if str(v).lower() not in source_vals]
        if stale:
            if not flagged:
                print("\n" + "=" * 60)
                print("[STALE DERIVED FIELD] grade_data not regenerated after re-parse")
                print("=" * 60)
                flagged = True
            print(f"  ! {derived_label}")
            print(f"      derived value(s): {derived}")
            print(
                f"      source samurai_json.{source_field}: {samurai.get(source_field)}"
            )
            print(f"      not supported by source: {stale}")
    if flagged:
        print("  => Source layer is already correct; this is a STALE grading cache.")
        print(
            "     Fix is a re-grade (calc_application), NOT a re-parse (parse_application)."
        )


def print_enrichment_diff(before_app, after_app):
    """Show which top-level fields changed during enrichment."""
    before_keys = set(before_app.keys())
    after_keys = set(after_app.keys())

    added = after_keys - before_keys
    removed = before_keys - after_keys

    changed = []
    for key in before_keys & after_keys:
        try:
            if before_app[key] != after_app[key]:
                changed.append(key)
        except Exception:
            changed.append(key)

    if added:
        print(f"  Added fields:   {sorted(added)}")
    if removed:
        print(f"  Removed fields: {sorted(removed)}")
    if changed:
        print(f"  Changed fields: {sorted(changed)}")
    if not added and not removed and not changed:
        print("  No changes detected")

    # Detailed samurai_json diff
    old_samurai = before_app.get("samurai_json") or {}
    new_samurai = after_app.get("samurai_json") or {}

    old_exp = len(old_samurai.get("experience", []))
    new_exp = len(new_samurai.get("experience", []))
    old_edu = len(old_samurai.get("education", []))
    new_edu = len(new_samurai.get("education", []))
    old_src = old_samurai.get("sources", [])
    new_src = new_samurai.get("sources", [])

    print("\n  Samurai JSON diff:")
    print(
        f"    Experience: {old_exp} -> {new_exp} {'(CHANGED)' if old_exp != new_exp else '(same)'}"
    )
    print(
        f"    Education:  {old_edu} -> {new_edu} {'(CHANGED)' if old_edu != new_edu else '(same)'}"
    )
    print(
        f"    Sources:    {old_src} -> {new_src} {'(CHANGED)' if old_src != new_src else '(same)'}"
    )

    # Show new enrichment-specific fields
    enrichment_fields = [
        "distance",
        "favorite_companies",
        "fortune500_companies",
        "top_hiring_companies",
        "restricted_companies",
        "majors_matching",
        "non_professional_features",
        "is_rehire_or_internal",
        "distance_by_past_reqs",
    ]
    changed_enrichment = []
    for f in enrichment_fields:
        old_val = before_app.get(f)
        new_val = after_app.get(f)
        if old_val != new_val:
            changed_enrichment.append(f)
    if changed_enrichment:
        print(f"\n  Enrichment fields changed: {changed_enrichment}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def parse_args():
    parser = argparse.ArgumentParser(
        description="Debug application_service enrichment for a specific Application"
    )
    # --- Required ---
    parser.add_argument("--account-id", required=True)
    parser.add_argument("--application-id", required=True)
    parser.add_argument("--environment", required=True)
    parser.add_argument("--cell", required=True)
    # --- Connection overrides ---
    parser.add_argument("--host", default=None, help="MongoDB host override")
    parser.add_argument("--username", default=None, help="MongoDB username override")
    parser.add_argument(
        "--req-id",
        default=None,
        help="Requisition ID to fetch. If omitted, auto-detected from application.",
    )
    # --- Execution mode ---
    parser.add_argument(
        "--no-external-services",
        action="store_true",
        help="Set call_external_services=False (skip ContactInfo, EmployeeLocation)",
    )
    parser.add_argument(
        "--entity-type",
        choices=["application", "crm_candidate", "employee"],
        default="application",
        help="Entity type to process (default: application)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and display data without running enrichment",
    )
    parser.add_argument(
        "--save-output",
        default=None,
        help="Save enriched application JSON to a file inside the container",
    )
    # --- Enricher isolation ---
    parser.add_argument(
        "--enricher",
        default=None,
        help="Run a SINGLE enricher by name or class (e.g. 'COMPANY', "
        "'IsRehireOrInternalEnricher'). Use --list-enrichers to see options.",
    )
    parser.add_argument(
        "--list-enrichers",
        action="store_true",
        help="List all enrichers grouped by category, then exit.",
    )
    # --- Verbosity ---
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable DEBUG logging and per-enricher tracing. "
        "No application-service code changes needed.",
    )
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


def main():
    args = parse_args()

    # --- Debug logger (initialised early, before HS imports) ---
    debug_logger = None
    if not args.no_debug_logs:
        try:
            debug_logger = _init_debug_logger(args.debug_logs_dir)
            print(f"[OK] Debug logging enabled -> {args.debug_logs_dir}")
        except Exception as e:
            print(f"[WARN] Could not init debug logger: {e}")
            print("  (continuing without debug logs)")

    # --- Password (local seeded mongo has no auth) ---
    password = os.environ.get("DEBUG_MONGO_PASSWORD", "")

    # --- Resolve credentials (local seeded mongo) ---
    host, username = resolve_credentials(
        args.environment,
        args.cell,
        password,
        username_override=args.username or os.environ.get("DEBUG_MONGO_USERNAME"),
        host_override=args.host,
    )

    # =======================================================================
    # Phase 1: Set env vars BEFORE any HS imports
    # =======================================================================
    print("\n" + "=" * 60)
    print("Phase 1: Setting environment variables")
    print("=" * 60)
    setup_env(args.environment, args.cell, password, username, host)
    print(f"[OK] Env vars set for {args.environment}/{args.cell}")

    # =======================================================================
    # Phase 2: Apply monkey-patches BEFORE importing HS application modules
    # =======================================================================
    print("\n" + "=" * 60)
    print("Phase 2: Applying patches")
    print("=" * 60)
    patch_config_loader()
    if args.verbose:
        enable_verbose_logging()
    patch_reporter()
    patch_profiling()
    patch_redis()
    patch_env_config()
    patch_sagemaker_endpoint_names(args.environment, args.cell)
    patch_s3_retry()
    patch_education_brain_resources()
    if debug_logger:
        patch_debug_logging(debug_logger)

    # =======================================================================
    # Phase 3: Connect to the local seeded MongoDB
    # =======================================================================
    print("\n" + "=" * 60)
    print("Phase 3: Connecting to local seeded MongoDB")
    print("=" * 60)
    client = connect_mongo(host, username, password)
    patch_hs_mongo_to_local()
    db_name = f"{args.account_id}_{args.environment}"
    db = require_database(client, db_name, "application")
    print(f"  Database: {db_name}")

    # =======================================================================
    # Phase 4: Fetch data
    # =======================================================================
    print("\n" + "=" * 60)
    print(f"Phase 4: Fetching Application {args.application_id}")
    print("=" * 60)

    application, method = find_application(db, args.application_id)
    if not application:
        print(
            f"[ERROR] Application '{args.application_id}' not found in {db_name}.application"
        )
        sys.exit(1)
    actual_id = application.get("_id")
    if method != "_id (exact)":
        print(f"  Found via {method}: actual _id = {actual_id}")
    print(f"[OK] Found Application: {actual_id}")

    if debug_logger:
        debug_logger.log_step(
            "application_fetched",
            {
                "application_id": str(actual_id),
                "account_id": args.account_id,
                "environment": args.environment,
                "cell": args.cell,
                "found_via": method,
            },
        )

    # --- Fetch requisition ---
    req = None
    if args.req_id:
        req, req_method = find_requisition(db, args.req_id)
        if req:
            print(f"[OK] Found Requisition: {req.get('_id')} (via {req_method})")
        else:
            print(
                f"[WARN] Requisition '{args.req_id}' not found. Proceeding without req."
            )
    else:
        for field in ["req_id", "job_req_id", "requisition_id"]:
            rid = application.get(field)
            if rid:
                req, req_method = find_requisition(db, str(rid))
                if req:
                    print(
                        f"[OK] Found Requisition via application.{field}: {req.get('_id')}"
                    )
                    break
        if not req:
            print(
                "[INFO] No requisition found. Only candidate-related enrichers will run."
            )

    # --- Fetch account settings ---
    print("\n  Searching for account settings...")
    account_settings = find_account_settings(client, args.account_id, args.environment)
    if not account_settings:
        print("[WARN] Account settings not found in MongoDB. Using minimal settings.")
        account_settings = {"_id": args.account_id}
    else:
        print(f"[OK] Found account settings for {args.account_id}")

    # =======================================================================
    # Show current state
    # =======================================================================
    print("\n" + "=" * 60)
    print("Current Application State")
    print("=" * 60)
    print_application_summary(application)
    warn_stale_derived_fields(application)

    if debug_logger:
        debug_logger.log_step(
            "before_state",
            {
                "application": application,
            },
        )

    if args.dry_run:
        print("\n[DRY RUN] Skipping enrichment.")
        if args.save_output:
            save_data = application
            with open(args.save_output, "w") as f:
                json.dump(save_data, f, indent=2, default=json_serializer)
            print(f"[OK] Saved to {args.save_output}")
        if debug_logger:
            debug_logger.finalize()
        return

    # =======================================================================
    # Phase 5: Build ApplicationProcessor via factory
    # =======================================================================
    print("\n" + "=" * 60)
    print("Phase 5: Building ApplicationProcessor")
    print("=" * 60)

    from hs_application_processor import application_processor_factory
    from hs_gimme.logging_service.logging_service import LoggingService

    logging_service = LoggingService().bind(
        account_id=args.account_id,
        application_id=str(actual_id),
        debug_mode=True,
    )

    call_external = not args.no_external_services
    print(f"  call_external_services: {call_external}")

    try:
        processor = application_processor_factory.build_application_service(
            environment=args.environment,
            logging_service=logging_service,
            account_id=args.account_id,
            call_external_services=call_external,
        )
    except Exception as e:
        print(f"[ERROR] Failed to build ApplicationProcessor: {type(e).__name__}: {e}")
        traceback.print_exc()
        sys.exit(1)

    print("[OK] ApplicationProcessor built")

    # --- --list-enrichers: show enricher registry and exit ---
    if args.list_enrichers:
        print("\n" + "=" * 60)
        print("Available Enrichers")
        print("=" * 60)
        list_all_enrichers(processor)
        return

    # --- --verbose: wrap enrichers for per-enricher tracing ---
    if args.verbose:
        wrap_enrichers_verbose(processor)

    # Print enricher summary (always)
    print("  Enrichers registered:")
    for name in processor.get_enricher_names():
        print(f"    - {name}")

    # =======================================================================
    # Phase 6: Run enrichment
    # =======================================================================

    if args.enricher:
        # ---- Single enricher mode ----
        print("\n" + "=" * 60)
        print(f"Phase 6: Running single enricher — {args.enricher}")
        print("=" * 60)

        cat, target_enricher = find_enricher_by_name(processor, args.enricher)
        if target_enricher is None:
            print(f"[ERROR] Enricher '{args.enricher}' not found.")
            print("  Use --list-enrichers to see available names.")
            sys.exit(1)
        print(f"  Found in category: {cat}\n")
        result = run_single_enricher(
            target_enricher,
            account_settings,
            application,
            req,
            verbose=args.verbose,
        )
    else:
        # ---- Full pipeline mode ----
        print("\n" + "=" * 60)
        print(f"Phase 6: Running enrichment (entity_type={args.entity_type})")
        print("=" * 60)

        from hs_application_processor.topology.context import Context

        app_copy = deepcopy(application)
        result = app_copy  # fallback if enrichment fails partway

        try:
            if args.entity_type == "application":
                result = processor.process(
                    application=app_copy,
                    req=req,
                    account_settings=account_settings,
                    context=Context(),
                )
            elif args.entity_type == "crm_candidate":
                result = processor.process_crm_candidate_enrichers(
                    account_settings=account_settings,
                    crm_candidate=app_copy,
                )
            elif args.entity_type == "employee":
                result = processor.process_employee_enrichers(
                    account_settings=account_settings,
                    employee=app_copy,
                )
            print("\n[OK] Enrichment completed")
        except Exception as e:
            print(f"\n[ERROR] Enrichment failed: {type(e).__name__}: {e}")
            traceback.print_exc()
            print("\n  Showing partial results below...")
            if debug_logger:
                debug_logger.log_step(
                    "enrichment_error",
                    {
                        "error_type": type(e).__name__,
                        "error_message": str(e),
                    },
                )

    # =======================================================================
    # Results
    # =======================================================================
    print("\n" + "=" * 60)
    print("AFTER enrichment")
    print("=" * 60)
    print_application_summary(result)

    # =======================================================================
    # Diff
    # =======================================================================
    print("\n" + "=" * 60)
    print("Enrichment Diff")
    print("=" * 60)
    print_enrichment_diff(application, result)

    if args.save_output:
        save_data = result
        with open(args.save_output, "w") as f:
            json.dump(save_data, f, indent=2, default=json_serializer)
        print(f"\n[OK] Saved to {args.save_output}")

    # --- Finalize debug logs ---
    if debug_logger:
        debug_logger.log_step(
            "final_enriched_output",
            {
                "application": result,
            },
        )
        debug_logger.finalize()


if __name__ == "__main__":
    main()
