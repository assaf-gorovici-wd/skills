#!/usr/bin/env python3
"""
Debug a specific Requisition through the req_processor pipeline.

Connects to a local MongoDB seeded from a mongodb-data-sync export (no Atlas),
fetches the Requisition, and runs the full ReqProcessor pipeline
(parsing + enrichment) with debug logging.

Designed to run INSIDE the req-service Docker container where all
HiredScore dependencies (including hs_models, hs_brainme) are available.

Usage (inside container):
    python /home/app/debug_req.py \
        --account-id arizona_wd \
        --req-id REQ-12345 \
        --environment production \
        --cell 0000
"""

import argparse
import json
import os
import re as re_module
import sys
import time
from copy import deepcopy
from datetime import datetime

from aws_context import apply_runtime_aws_context, patch_sagemaker_endpoint_names
from datasync_fetch import (
    connect_mongo_db as connect_mongo_direct,
    patch_hs_mongo_to_local,
    resolve_credentials,
    setup_base_env,
)

# ---------------------------------------------------------------------------
# Set env vars that HS modules read at import time
# ---------------------------------------------------------------------------


def setup_env(environment, cell, password, username, host):
    apply_runtime_aws_context(environment, cell)
    setup_base_env(environment, cell, host, username, password)
    os.environ.setdefault("HS_CONFIGURATION_FOLDER", "/opt/HSConfiguration")
    os.environ["DISABLE_MODELS_CACHE"] = "1"
    os.environ.setdefault("MODELS_ENVIRONMENT", environment)
    os.environ.setdefault("MODELS_LLM_REQ_PARSER_MODEL_ENVIRONMENT", environment)
    os.environ.setdefault("SERVICES_ENVIRONMENT", environment)
    os.environ.setdefault("SERVICES_PROFESSIONS_SERVICE_ENVIRONMENT", environment)
    os.environ.setdefault("SERVICES_PROFESSIONS_ND_SERVICE_ENVIRONMENT", environment)
    os.environ.setdefault("SERVICES_SKILLS_SERVICE_ENVIRONMENT", environment)
    os.environ.setdefault("MONGO_ENVIRONMENT", environment)
    os.environ.setdefault("MONGO_READ_ENVIRONMENT", environment)
    os.environ.setdefault("MONGO_WRITE_ENVIRONMENT", environment)


# ---------------------------------------------------------------------------
# Monkey-patches
# ---------------------------------------------------------------------------


def patch_client_settings():
    """Pre-patch hs_gimme.constants.clients to handle unreachable
    AccountSettingsService (Redis/HTTP) when running locally."""
    try:
        pass
    except (AttributeError, Exception):
        mod = sys.modules.get("hs_gimme.constants.clients")
        if mod is not None:
            if not isinstance(getattr(mod, "CLIENT_SETTINGS", None), dict):
                mod.CLIENT_SETTINGS = {}
            print("[OK] Patched CLIENT_SETTINGS (AccountSettingsService unreachable)")
        else:
            import types

            fake = types.ModuleType("hs_gimme.constants.clients")
            fake.CLIENT_SETTINGS = {}
            fake.get_client_settings = lambda: {}
            sys.modules["hs_gimme.constants.clients"] = fake
            print("[OK] Injected stub hs_gimme.constants.clients module")


def patch_env_config():
    """Patch get_models_path to return a valid path since HSConfiguration
    Jinja templates don't resolve outside deployed environments."""
    import hs_gimme.env_config as env_config

    env_config.get_models_path = lambda manager=True, service_name=None: (
        "/tmp/model_manager"
    )
    print("[OK] Patched get_models_path -> /tmp/model_manager")


def patch_tokenizer_fallback():
    """Make the LLM tokenizer loading non-fatal — if S3/KMS access fails, the
    tokenizer is set to None and InputPreprocessor truncates by character count
    instead of token count."""
    try:
        from hs_req_processor.req_parser.llm_parser import req_parser as llm_module

        original_fn = (
            llm_module.get_llm_parser_tokenizer.__wrapped__
            if hasattr(llm_module.get_llm_parser_tokenizer, "__wrapped__")
            else llm_module.get_llm_parser_tokenizer
        )

        def safe_get_tokenizer():
            try:
                return original_fn()
            except Exception as e:
                print(
                    f"  [WARN] LLM tokenizer unavailable ({type(e).__name__}), "
                    "falling back to char-based truncation"
                )
                return None

        llm_module.get_llm_parser_tokenizer = safe_get_tokenizer
        print("[OK] Patched get_llm_parser_tokenizer (fallback to None on error)")
    except ImportError:
        pass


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


def patch_sagemaker_client_timeouts():
    """Relax SageMaker Runtime timeouts for local Docker debugging.

    Default hs_models Config uses connect_timeout=1 and no explicit read_timeout,
    which resolves to a very short read timeout and fails under typical
    home-network or cold-start latency to production endpoints.
    """
    try:
        from botocore.config import Config
        from hs_gimme.env_utils.env_utils import get_current_region
        from hs_models.utils import sagemaker_client_utils as scu

        def _debug_sagemaker_config():
            return Config(
                region_name=get_current_region(),
                connect_timeout=60,
                read_timeout=600,
                retries={"mode": "adaptive", "max_attempts": 5},
            )

        scu.get_sagemaker_client_config = _debug_sagemaker_config
        print("[OK] Patched get_sagemaker_client_config (debug read_timeout=600s)")
    except ImportError as e:
        print(f"  [WARN] Could not patch SageMaker client timeouts: {e}")


# ---------------------------------------------------------------------------
# Debug logging monkey-patches
# ---------------------------------------------------------------------------


def _init_debug_logger(debug_logs_dir):
    """Import and initialise the LocalDebugLogger (mounted into /home/app/)."""
    sys.path.insert(0, "/home/app")
    from local_debug_logger import LocalDebugLogger

    return LocalDebugLogger("req_processor", output_dir=debug_logs_dir)


def patch_debug_logging(logger, skip_enrichment=False):
    """Monkey-patch pipeline classes to log intermediate results."""
    _patch_llm_req_parser(logger)
    _patch_english_translation(logger)
    _patch_parsing_workflow(logger)
    _patch_skills_parsers(logger)
    if not skip_enrichment:
        _patch_enrichment_workflow(logger)
    print("[OK] Patched pipeline classes for debug logging")


def _patch_llm_req_parser(logger):
    """Intercept LLM input, raw TGI output, and postprocessed output."""
    try:
        from hs_req_processor.req_parser.llm_parser.req_parser import LLMReqParser
    except ImportError:
        print("  [WARN] Could not import LLMReqParser for debug logging")
        return

    # --- build_req_json: full LLM orchestration ---
    original_build = LLMReqParser.build_req_json

    def patched_build(self, req_input, job_title):
        input_info = {}
        if isinstance(req_input, dict):
            input_info = {
                "job_title": job_title,
                "input_keys": list(req_input.keys()),
                "num_sentences": sum(
                    1 for v in req_input.values() if isinstance(v, str)
                ),
            }
        else:
            input_info = {
                "job_title": job_title,
                "input_type": type(req_input).__name__,
            }

        logger.log_step(
            "llm_build_start", input_info, summary=f"job_title='{job_title}'"
        )
        logger.log_raw_output(
            "llm_input",
            json.dumps(req_input, default=str, indent=2)
            if isinstance(req_input, dict)
            else str(req_input),
        )
        t0 = time.time()
        result = original_build(self, req_input, job_title)
        elapsed = time.time() - t0
        logger.log_step(
            "llm_build_result",
            {
                "elapsed_seconds": round(elapsed, 3),
                "result": result,
                "experience_count": len(result.get("experience", []))
                if isinstance(result, dict)
                else None,
                "education_count": len(result.get("education", []))
                if isinstance(result, dict)
                else None,
                "is_valid_json": result.get("debug_info", {}).get("is_valid_json")
                if isinstance(result, dict)
                else None,
            },
            summary=f"elapsed={elapsed:.1f}s",
        )
        logger.log_raw_output(
            "llm_output",
            json.dumps(result, default=str, indent=2)
            if isinstance(result, dict)
            else str(result),
        )
        return result

    LLMReqParser.build_req_json = patched_build

    # --- call_endpoint_stream: raw TGI output ---
    original_call = LLMReqParser.call_endpoint_stream
    if hasattr(original_call, "__wrapped__"):
        original_call = original_call.__wrapped__

    def patched_call(self, llm_input):
        logger.log_step(
            "llm_tgi_input",
            {
                "input_length": len(llm_input),
                "input_preview": llm_input[:1000],
            },
            summary=f"input_length={len(llm_input)} chars",
        )

        t0 = time.time()
        result = original_call(self, llm_input)
        elapsed = time.time() - t0
        generated_text, recall_flag, total_tokens = result

        logger.log_step(
            "llm_tgi_output",
            {
                "generated_text": generated_text,
                "recall_to_avoid_timeout": recall_flag,
                "total_tokens": total_tokens,
                "elapsed_seconds": round(elapsed, 3),
            },
            summary=f"tokens={total_tokens}, elapsed={elapsed:.1f}s, recall={recall_flag}",
        )
        logger.log_raw_output("llm_raw_output", generated_text)
        return result

    LLMReqParser.call_endpoint_stream = patched_call

    # --- postprocess_llm_output: after JSON repair ---
    original_postprocess = LLMReqParser.postprocess_llm_output

    def patched_postprocess(self, llm_output, original_req_input):
        logger.log_step(
            "llm_pre_postprocess",
            {
                "raw_output_length": len(llm_output),
                "raw_output_preview": llm_output[:2000],
            },
        )
        result = original_postprocess(self, llm_output, original_req_input)
        logger.log_step(
            "llm_postprocessed",
            {
                "result": result,
                "experience": result.get("experience")
                if isinstance(result, dict)
                else None,
                "education": result.get("education")
                if isinstance(result, dict)
                else None,
                "debug_info": result.get("debug_info")
                if isinstance(result, dict)
                else None,
            },
        )
        return result

    LLMReqParser.postprocess_llm_output = patched_postprocess
    print(
        "  [PATCHED] LLMReqParser (build_req_json, call_endpoint_stream, postprocess)"
    )


def _patch_english_translation(logger):
    """Intercept English translation results."""
    try:
        from hs_req_processor.req_parser.english_translation.english_translation_parser import (
            EnglishTranslationParser,
        )
    except ImportError:
        print("  [WARN] Could not import EnglishTranslationParser for debug logging")
        return

    original_get = EnglishTranslationParser.get_english_job_listing_sentences

    def patched_get(self, req):
        t0 = time.time()
        result = original_get(self, req)
        elapsed = time.time() - t0
        logger.log_step(
            "english_translation",
            {
                "elapsed_seconds": round(elapsed, 3),
                "num_sentences": len(result) if isinstance(result, dict) else None,
                "result_preview": dict(list(result.items())[:5])
                if isinstance(result, dict)
                else str(result)[:500],
            },
            summary=f"elapsed={elapsed:.1f}s, sentences={len(result) if isinstance(result, dict) else '?'}",
        )
        return result

    EnglishTranslationParser.get_english_job_listing_sentences = patched_get
    print("  [PATCHED] EnglishTranslationParser (get_english_job_listing_sentences)")


def _patch_parsing_workflow(logger):
    """Intercept full parsing workflow."""
    try:
        from hs_req_processor.req_parser.req_parsing_workflow import ReqParsingWorkflow
    except ImportError:
        print("  [WARN] Could not import ReqParsingWorkflow for debug logging")
        return

    original_parse = ReqParsingWorkflow.parse_req

    def patched_parse(
        self, req_data, translate_if_required=True, account_settings=None
    ):
        logger.log_step(
            "parsing_workflow_input",
            {
                "req_id": req_data.get("_id"),
                "job_title": req_data.get("job_title"),
                "job_listing_length": len(req_data.get("job_listing", "") or ""),
                "has_job_listing": bool(req_data.get("job_listing")),
                "has_job_title": bool(req_data.get("job_title")),
                "translate_if_required": translate_if_required,
                "bedrock_refinement_enabled": bool(
                    account_settings
                    and account_settings.get("spotlight_brain", {}).get(
                        "llm_basic_qualifications_enabled"
                    )
                ),
            },
        )
        t0 = time.time()
        result = original_parse(
            self, req_data, translate_if_required, account_settings=account_settings
        )
        elapsed = time.time() - t0
        logger.log_step(
            "parsing_workflow_result",
            {
                "elapsed_seconds": round(elapsed, 3),
                "experience": result.get("experience"),
                "education": result.get("education"),
                "skills_count": len(result.get("skills") or []),
                "wd_skills_count": len(result.get("wd_skills") or []),
                "kb_skills_count": len(result.get("knowledge_base_skills") or []),
                "certifications": result.get("certifications"),
                "parser_type": result.get("parser_type"),
                "job_listing_sentences_count": len(
                    result.get("job_listing_sentences") or {}
                ),
            },
            summary=f"elapsed={elapsed:.1f}s, skills={len(result.get('skills') or [])}",
        )
        logger.log_raw_output("parsed_req", json.dumps(result, default=str, indent=2))
        return result

    ReqParsingWorkflow.parse_req = patched_parse
    print("  [PATCHED] ReqParsingWorkflow (parse_req)")


def _patch_skills_parsers(logger):
    """Intercept skills extraction steps."""
    try:
        from hs_req_processor.req_parser.skills.job_listing_skills_parser import (
            JobListingSkillsParser,
        )

        original_parse_skills = JobListingSkillsParser.parse_skills

        def patched_parse_skills(self, job_listing_sentences, req):
            t0 = time.time()
            result = original_parse_skills(self, job_listing_sentences, req)
            elapsed = time.time() - t0
            logger.log_step(
                "job_listing_skills",
                {
                    "elapsed_seconds": round(elapsed, 3),
                    "skills_count": len(result) if isinstance(result, list) else None,
                    "skills_preview": result[:10]
                    if isinstance(result, list)
                    else result,
                },
                summary=f"elapsed={elapsed:.1f}s, count={len(result) if isinstance(result, list) else '?'}",
            )
            return result

        JobListingSkillsParser.parse_skills = patched_parse_skills
        print("  [PATCHED] JobListingSkillsParser (parse_skills)")
    except ImportError:
        print("  [WARN] Could not import JobListingSkillsParser for debug logging")

    try:
        from hs_req_processor.req_parser.skills.kb_skills_extractor import (
            KnowledgeBaseSkillsExtractor,
        )

        original_kb = KnowledgeBaseSkillsExtractor.get_skills_for_req

        def patched_kb(self, req, job_listing_inner_titles_indexes):
            t0 = time.time()
            result = original_kb(self, req, job_listing_inner_titles_indexes)
            elapsed = time.time() - t0
            logger.log_step(
                "kb_skills",
                {
                    "elapsed_seconds": round(elapsed, 3),
                    "skills_count": len(result) if isinstance(result, list) else None,
                    "skills_preview": result[:10]
                    if isinstance(result, list)
                    else result,
                },
                summary=f"elapsed={elapsed:.1f}s, count={len(result) if isinstance(result, list) else '?'}",
            )
            return result

        KnowledgeBaseSkillsExtractor.get_skills_for_req = patched_kb
        print("  [PATCHED] KnowledgeBaseSkillsExtractor (get_skills_for_req)")
    except ImportError:
        print(
            "  [WARN] Could not import KnowledgeBaseSkillsExtractor for debug logging"
        )


def _patch_enrichment_workflow(logger):
    """Intercept enrichment workflow."""
    try:
        from hs_req_processor.req_enricher.req_enriching_workflow import (
            ReqEnrichmentWorkflow,
        )
    except ImportError:
        print("  [WARN] Could not import ReqEnrichmentWorkflow for debug logging")
        return

    original_enrich = ReqEnrichmentWorkflow.enrich

    def patched_enrich(self, req, account_settings):
        logger.log_step(
            "enrichment_input",
            {
                "req_id": req.get("_id"),
                "has_experience": bool(req.get("experience")),
                "has_education": bool(req.get("education")),
                "has_skills": bool(req.get("skills")),
                "has_job_listing": bool(req.get("job_listing")),
                "has_job_title": bool(req.get("job_title")),
            },
        )
        t0 = time.time()
        result = original_enrich(self, req, account_settings)
        elapsed = time.time() - t0
        logger.log_step(
            "enrichment_result",
            {
                "elapsed_seconds": round(elapsed, 3),
                "min_years_experience": result.get("min_years_of_relevant_experience"),
                "max_years_experience": result.get("max_years_of_relevant_experience"),
                "job_education": result.get("job_education"),
                "seniority_level": result.get("seniority_level"),
                "top_category": result.get("top_category"),
                "clean_job_title": result.get("clean_job_title"),
                "is_recent_grad": result.get("is_recent_grad"),
                "categories": result.get("categories"),
                "skills_count": len(result.get("skills", [])),
                "basic_qualifications": result.get("basic_qualifications"),
            },
            summary=f"elapsed={elapsed:.1f}s, seniority={result.get('seniority_level')}, "
            f"education={result.get('job_education')}",
        )
        logger.log_raw_output("enriched_req", json.dumps(result, default=str, indent=2))
        return result

    ReqEnrichmentWorkflow.enrich = patched_enrich
    print("  [PATCHED] ReqEnrichmentWorkflow (enrich)")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def json_serializer(obj):
    if isinstance(obj, datetime):
        return obj.isoformat()
    if hasattr(obj, "__str__"):
        return str(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


def find_req(db, req_id, collection_name="req"):
    """Find a requisition using multiple search strategies."""
    collection = db[collection_name]

    # Strategy 1: exact _id
    req = collection.find_one({"_id": req_id})
    if req:
        return req, "_id (exact)"

    # Strategy 2: ObjectId
    try:
        from bson import ObjectId

        req = collection.find_one({"_id": ObjectId(req_id)})
        if req:
            return req, "_id (ObjectId)"
    except Exception:
        pass

    # Strategy 3: external_id
    req = collection.find_one({"external_id": req_id})
    if req:
        return req, "external_id (exact)"

    # Strategy 4: prefix regex on _id
    req = collection.find_one(
        {"_id": re_module.compile(f"^{re_module.escape(req_id)}")}
    )
    if req:
        return req, "_id (prefix)"

    # Strategy 5: prefix regex on external_id
    req = collection.find_one(
        {"external_id": re_module.compile(f"^{re_module.escape(req_id)}")}
    )
    if req:
        return req, "external_id (prefix)"

    return None, None


def load_account_settings(account_id, db=None, environment=None):
    """Load account settings from HSAccountSettings YAML files or MongoDB.

    Looks in the standard layout:
        <settings_path>/account_settings/<env>/<account>/config.yml
        <settings_path>/account_settings/all_environments/<account>/config.yml
    Falls back to the legacy flat layout and then to MongoDB.
    """
    import yaml as _yaml

    settings_path = os.environ.get("HIREDSCORE_SETTINGS_PATH", "/opt/HSAccountSettings")

    def _try_load(path):
        if os.path.exists(path):
            try:
                with open(path) as f:
                    return _yaml.safe_load(f) or {}
            except Exception as e:
                print(f"  [WARN] Could not load {path}: {e}")
        return None

    merged = {}
    all_env_path = os.path.join(
        settings_path, "account_settings", "all_environments", account_id, "config.yml"
    )
    d = _try_load(all_env_path)
    if d:
        merged.update(d)
        print(f"[OK] Loaded all_environments settings from {all_env_path}")

    if environment:
        env_path = os.path.join(
            settings_path, "account_settings", environment, account_id, "config.yml"
        )
        d = _try_load(env_path)
        if d:
            merged.update(d)
            print(f"[OK] Loaded {environment} settings from {env_path}")

    legacy_path = os.path.join(settings_path, account_id, "account_settings.yml")
    d = _try_load(legacy_path)
    if d:
        merged.update(d)
        print(f"[OK] Loaded legacy settings from {legacy_path}")

    if merged:
        merged["_id"] = account_id
        return merged

    if db is not None:
        try:
            settings_doc = db["account_settings"].find_one({"_id": account_id})
            if settings_doc:
                print("[OK] Loaded account settings from MongoDB")
                return settings_doc
        except Exception as e:
            print(f"[WARN] Could not load account settings from MongoDB: {e}")

    print("[WARN] Using minimal account settings (some enrichment steps may fail)")
    return {"_id": account_id}


def print_req_summary(req, label=""):
    """Print a concise summary of a req's key fields."""
    if not req:
        print(f"  {label}: (empty / None)")
        return

    req_id = req.get("_id", "?")
    job_title = req.get("job_title", "?")
    job_listing = req.get("job_listing", "")
    experience = req.get("experience", [])
    education = req.get("education", [])
    skills = req.get("skills", [])
    parsing_version = req.get("parsing_version")
    seniority = req.get("seniority_level")
    top_category = req.get("top_category")
    min_exp = req.get("min_years_of_relevant_experience")
    job_edu = req.get("job_education")

    print(f"  {label}:")
    print(f"    Req ID:          {req_id}")
    print(f"    Job Title:       {job_title}")
    print(f"    Job Listing:     {len(job_listing)} chars")
    print(f"    Parsing Version: {parsing_version}")
    print(f"    Experience:      {len(experience)} requirements")
    for i, exp in enumerate(experience[:3]):
        if isinstance(exp, dict):
            kind = exp.get("type", "?")
            text = exp.get("text", str(exp))[:80]
            print(f"      [{i}] {kind}: {text}")
        else:
            print(f"      [{i}] {str(exp)[:80]}")
    if len(experience) > 3:
        print(f"      ... and {len(experience) - 3} more")
    print(f"    Education:       {len(education)} requirements")
    for i, edu in enumerate(education[:3]):
        if isinstance(edu, dict):
            degree = edu.get("degree", edu.get("text", str(edu)))[:80]
            print(f"      [{i}] {degree}")
        else:
            print(f"      [{i}] {str(edu)[:80]}")
    if len(education) > 3:
        print(f"      ... and {len(education) - 3} more")
    print(f"    Skills:          {len(skills)} skills")
    print(f"    Seniority:       {seniority}")
    print(f"    Top Category:    {top_category}")
    print(f"    Min Experience:  {min_exp}")
    print(f"    Job Education:   {job_edu}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def parse_args():
    parser = argparse.ArgumentParser(
        description="Debug req_processor for a specific Requisition"
    )
    parser.add_argument("--account-id", required=True)
    parser.add_argument(
        "--req-id", required=True, help="Requisition _id, external_id, or prefix"
    )
    parser.add_argument("--environment", required=True)
    parser.add_argument("--cell", required=True)
    parser.add_argument("--host", default=None, help="MongoDB host override")
    parser.add_argument("--username", default=None, help="MongoDB username override")
    parser.add_argument(
        "--collection", default="req", help="MongoDB collection name (default: req)"
    )
    parser.add_argument(
        "--skip-enrichment",
        action="store_true",
        help="Run parsing only; skip enrichment phase",
    )
    parser.add_argument(
        "--skip-translation", action="store_true", help="Skip English translation step"
    )
    parser.add_argument(
        "--skip-external-services",
        action="store_true",
        help="Disable Skills Service client (KB skills)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and display the Requisition without re-processing",
    )
    parser.add_argument(
        "--save-output", default=None, help="Save result req to a JSON file"
    )
    parser.add_argument(
        "--load-req",
        default=None,
        help="Load req data from a JSON file instead of MongoDB",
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
    parser.add_argument(
        "--force-enable-bq-refinement",
        action="store_true",
        help="Set spotlight_brain.llm_basic_qualifications_enabled=True for this run "
        "(Bedrock BQ refinement / llm_parser_refined)",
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

    # === Phase 1: Set env vars BEFORE HS imports ===
    print("\n" + "=" * 60)
    print("Phase 1: Setting environment variables")
    print("=" * 60)
    setup_env(args.environment, args.cell, password, username, host)
    print(f"[OK] Env vars set for {args.environment}/{args.cell}")

    # === Phase 2: Connect to the local seeded MongoDB ===
    print("\n" + "=" * 60)
    print("Phase 2: Connecting to local seeded MongoDB")
    print("=" * 60)
    db_name = f"{args.account_id}_{args.environment}"
    db = connect_mongo_direct(host, username, password, db_name)
    patch_hs_mongo_to_local()

    # === Phase 3: Fetch or load req ===
    print("\n" + "=" * 60)
    if args.load_req:
        print(f"Phase 3: Loading Requisition from {args.load_req}")
    else:
        print(f"Phase 3: Fetching Requisition {args.req_id}")
    print("=" * 60)

    if args.load_req:
        with open(args.load_req) as f:
            req = json.load(f)
        print(f"[OK] Loaded req from {args.load_req}")
        if "_id" not in req:
            req["_id"] = args.req_id
    else:
        req, method = find_req(db, args.req_id, args.collection)
        if not req:
            print(
                f"[ERROR] Requisition '{args.req_id}' not found in collection '{args.collection}'"
            )
            print(f"  Database: {db_name}")
            print("  Tried: exact _id, ObjectId, external_id, prefix regex")
            sys.exit(1)
        actual_id = req.get("_id")
        if method != "_id (exact)":
            print(f"  Found via {method}: actual _id = {actual_id}")
        print(f"[OK] Found Requisition: {actual_id}")

    if debug_logger:
        debug_logger.log_step(
            "req_fetched",
            {
                "req_id": str(req.get("_id")),
                "account_id": args.account_id,
                "environment": args.environment,
                "cell": args.cell,
            },
        )

    # === Phase 4: Load account settings ===
    print("\n" + "=" * 60)
    print("Phase 4: Loading account settings")
    print("=" * 60)
    account_settings = load_account_settings(
        args.account_id, db=db, environment=args.environment
    )

    if args.force_enable_bq_refinement:
        account_settings.setdefault("spotlight_brain", {})[
            "llm_basic_qualifications_enabled"
        ] = True
        print("[OK] Forced spotlight_brain.llm_basic_qualifications_enabled = True")

    # === Show current state ===
    print("\n" + "=" * 60)
    print("BEFORE re-processing")
    print("=" * 60)
    print_req_summary(req, "Current state")

    if debug_logger:
        debug_logger.log_step(
            "before_state",
            {
                "req": req,
            },
        )

    if args.dry_run:
        print("\n[DRY RUN] Skipping re-processing.")
        dry_run_req = req
        print(json.dumps(dry_run_req, indent=2, default=json_serializer))
        if args.save_output:
            with open(args.save_output, "w") as f:
                json.dump(dry_run_req, f, indent=2, default=json_serializer)
            print(f"[OK] Saved to {args.save_output}")
        if debug_logger:
            debug_logger.finalize()
        return

    # === Phase 5: Patch pipeline ===
    print("\n" + "=" * 60)
    print("Phase 5: Patching pipeline")
    print("=" * 60)
    patch_client_settings()
    patch_env_config()
    patch_sagemaker_endpoint_names(args.environment, args.cell)
    patch_s3_retry()
    patch_tokenizer_fallback()
    patch_sagemaker_client_timeouts()
    if debug_logger:
        patch_debug_logging(debug_logger, skip_enrichment=args.skip_enrichment)

    # === Phase 6: Build pipeline (HS imports happen here) ===
    print("\n" + "=" * 60)
    print("Phase 6: Building processing pipeline")
    print("=" * 60)

    from hs_brainme.utils.google_translate_api.google_translate_api import (
        GoogleTranslateApi,
    )

    _original_gta_init = GoogleTranslateApi.__init__

    def _safe_gta_init(self, *a, **kw):
        try:
            _original_gta_init(self, *a, **kw)
        except Exception:
            self.db = a[0] if a else kw.get("db")
            self.logging_service = a[1] if len(a) > 1 else kw.get("logging_service")
            self.target_language = kw.get("target_language", "en")
            self.return_only_from_cache = True
            self.translate_client = None

    GoogleTranslateApi.__init__ = _safe_gta_init
    print(
        "[OK] Patched GoogleTranslateApi.__init__ (fallback to cache-only on secret failure)"
    )

    from hs_gimme.logging_service.logging_service import LoggingService
    from hs_req_processor.req_parser.req_parsing_workflow import ReqParsingWorkflow
    from hs_req_processor.req_processor import ReqProcessor

    logging_service = LoggingService().bind(
        account_id=args.account_id,
        req_id=str(req.get("_id")),
        debug_mode=True,
    )

    translate_api = GoogleTranslateApi(db, logging_service)
    use_client = not args.skip_external_services

    parsing_workflow = ReqParsingWorkflow(
        logging_service, translate_api, use_client=use_client
    )
    print(f"[OK] ReqParsingWorkflow ready (use_client={use_client})")

    processor = None
    enrichment_workflow = None
    if not args.skip_enrichment:
        try:
            from hs_gimme.address_info_service.address_info_service import (
                get_address_info_service,
            )
            from hs_gimme.organization.company_retrieval import CompanyRetrieval
            from hs_req_processor.req_enricher.req_enriching_workflow import (
                ReqEnrichmentWorkflow,
            )

            address_info_service = get_address_info_service(
                args.environment, args.account_id, logging_service
            )
            company_retrieval = CompanyRetrieval(
                mongo_client_db=None,
                account_settings=account_settings,
                logging_service=logging_service,
            )
            enrichment_workflow = ReqEnrichmentWorkflow(
                logging_service, address_info_service, company_retrieval
            )
            processor = ReqProcessor(
                parsing_workflow, enrichment_workflow, logging_service
            )
            print("[OK] Full ReqProcessor ready (parsing + enrichment)")
        except Exception as e:
            print(f"[WARN] Could not build enrichment pipeline: {e}")
            print("  Falling back to parsing-only mode")
            args.skip_enrichment = True

    # === Phase 7: Run pipeline ===
    print("\n" + "=" * 60)
    if args.skip_enrichment:
        print("Phase 7: Running parsing only (skip-enrichment)")
    else:
        print("Phase 7: Running full pipeline (parsing + enrichment)")
    print("=" * 60)

    try:
        req_copy = deepcopy(req)
        t0 = time.time()

        if args.skip_enrichment:
            result = parsing_workflow.parse_req(
                req_copy,
                translate_if_required=(not args.skip_translation),
                account_settings=account_settings,
            )
            print(f"\n[OK] Parsing completed in {time.time() - t0:.1f}s")
        else:
            result = processor.process_req(req_copy, account_settings, force=True)
            print(f"\n[OK] Full processing completed in {time.time() - t0:.1f}s")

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

    # === Results ===
    print("\n" + "=" * 60)
    print("AFTER re-processing")
    print("=" * 60)
    print_req_summary(result, "Processed state")

    # === Diff ===
    print("\n" + "=" * 60)
    print("Diff Summary")
    print("=" * 60)

    def _diff(field, old_val, new_val, fmt=str):
        changed = old_val != new_val
        old_display = fmt(old_val) if old_val is not None else "(none)"
        new_display = fmt(new_val) if new_val is not None else "(none)"
        marker = "(CHANGED)" if changed else "(same)"
        print(f"  {field:30s}: {old_display} -> {new_display} {marker}")

    _diff(
        "experience count",
        len(req.get("experience", [])),
        len(result.get("experience", [])),
    )
    _diff(
        "education count",
        len(req.get("education", [])),
        len(result.get("education", [])),
    )
    _diff("skills count", len(req.get("skills", [])), len(result.get("skills", [])))
    _diff("parsing_version", req.get("parsing_version"), result.get("parsing_version"))
    _diff("seniority_level", req.get("seniority_level"), result.get("seniority_level"))
    _diff("top_category", req.get("top_category"), result.get("top_category"))
    _diff(
        "min_years_experience",
        req.get("min_years_of_relevant_experience"),
        result.get("min_years_of_relevant_experience"),
    )
    _diff("job_education", req.get("job_education"), result.get("job_education"))
    _diff("clean_job_title", req.get("clean_job_title"), result.get("clean_job_title"))
    _diff("is_recent_grad", req.get("is_recent_grad"), result.get("is_recent_grad"))
    _diff("parser_type", req.get("parser_type"), result.get("parser_type"))

    # --- Save output ---
    display_result = result

    if args.save_output:
        with open(args.save_output, "w") as f:
            json.dump(display_result, f, indent=2, default=json_serializer)
        print(f"\n[OK] Saved to {args.save_output}")

    # --- Print full result ---
    print("\n" + "=" * 60)
    print("Full result req (JSON)")
    print("=" * 60)
    print(json.dumps(display_result, indent=2, default=json_serializer))

    # --- Finalize debug logs ---
    if debug_logger:
        debug_logger.log_step(
            "final_output",
            {
                "req": result,
            },
        )
        debug_logger.finalize()


if __name__ == "__main__":
    main()
