#!/usr/bin/env python3
"""
Debug a specific Application through the candidate_parsing pipeline.

Connects to a local MongoDB seeded from a mongodb-data-sync export (no Atlas),
fetches the Application, and runs the full ParseResumeHybridWorkflow pipeline
in read-only mode (no MongoDB writes).

Designed to run INSIDE the candidate_parsing Docker container where all
HiredScore dependencies (including python-poppler) are available.

Usage (inside container):
    python /home/app/debug_application.py \
        --account-id arizona_wd \
        --application-id ACNATCI-4876908-S1866476 \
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
from urllib.parse import unquote

from aws_context import apply_runtime_aws_context, patch_sagemaker_endpoint_names
from datasync_fetch import (
    connect_mongo_db as connect_mongo_direct,
    patch_hs_mongo_to_local,
    resolve_credentials,
    setup_base_env,
)

resume_workflow_state = {"error": None}


def parse_resume_s3_uri(uri):
    value = (uri or "").strip()
    if not value.startswith("s3://"):
        raise ValueError("Resume URI must start with s3://")
    bucket, separator, key = value[5:].partition("/")
    key = unquote(key)
    if not separator or not bucket or not key:
        raise ValueError("Resume URI must include both bucket and object key")
    return bucket, key


def apply_resume_s3_uri(application, uri):
    bucket, key = parse_resume_s3_uri(uri)
    selected_hash = application.get("new_selected_resume_hash")
    selected_resume = next(
        (
            attachment
            for attachment in application.get("new_attachments") or []
            if attachment.get("hash") == selected_hash
            and attachment.get("is_active", True)
        ),
        None,
    )
    if selected_resume is None:
        raise ValueError("Application has no active selected resume attachment")
    selected_resume["bucket"] = bucket
    selected_resume["unique_key"] = key
    selected_resume["pdf_unique_key"] = key
    selected_resume["file_name"] = key.rsplit("/", 1)[-1]
    return bucket


# ---------------------------------------------------------------------------
# Set env vars that HS modules read at import time
# ---------------------------------------------------------------------------


def _apply_resume_parser_sagemaker_env_fallback(environment):
    """Use a SageMaker *region/env* that actually hosts the resume parser endpoint.

    `production_de` often has no `production-de-llm-resume-parser-model` (local
    Docker debug hits ValidationError). The model client can target the US
    `production-llm-resume-parser-model` instead by setting
    ``MODELS_LLM_RESUME_PARSER_MODEL_ENVIRONMENT`` for this model only.

    Opt out: ``HS_RESUME_PARSER_SM_ENV_FALLBACK=0`` (or ``false``).
    Override target env: ``HS_RESUME_PARSER_SM_FALLBACK_ENV`` (default ``production``).
    """
    if environment != "production_de":
        return
    flag = os.environ.get("HS_RESUME_PARSER_SM_ENV_FALLBACK", "1").lower()
    if flag in ("0", "false", "no", "off"):
        return
    if os.environ.get("MODELS_LLM_RESUME_PARSER_MODEL_ENVIRONMENT"):
        return
    target = (
        os.environ.get("HS_RESUME_PARSER_SM_FALLBACK_ENV") or "production"
    ).strip()
    if not target:
        return
    os.environ["MODELS_LLM_RESUME_PARSER_MODEL_ENVIRONMENT"] = target
    print(
        f"[OK] Resume parser SageMaker env fallback: MODELS_LLM_RESUME_PARSER_MODEL_ENVIRONMENT={target!r} "
        f"(HIREDSCORE_ENVIRONMENT remains {environment!r})"
    )


def setup_env(environment, cell, password, username, host):
    apply_runtime_aws_context(environment, cell)
    setup_base_env(environment, cell, host, username, password)
    os.environ.setdefault("HS_CONFIGURATION_FOLDER", "/opt/HSConfiguration")
    _apply_resume_parser_sagemaker_env_fallback(environment)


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
# Monkey-patches
# ---------------------------------------------------------------------------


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


def patch_env_config():
    """Patch get_models_path to return a valid path since HSConfiguration
    Jinja templates don't resolve outside deployed environments."""
    import hs_gimme.env_config as env_config

    env_config.get_models_path = lambda manager=True, service_name=None: (
        "/tmp/model_manager"
    )
    print("[OK] Patched get_models_path -> /tmp/model_manager")


def patch_candidate_parsing_workflow_factory(db):
    """
    Monkey-patch CandidateParsingWorkflowFactory.create_candidate_parsing_workflow
    to use our direct pymongo DB handle instead of going through HSConfiguration.
    Also makes save_resume a no-op (read-only mode).
    """
    from hs_candidate_parsing.candidate_parsing_workflow import CandidateParsingWorkflow
    from hs_candidate_parsing.dependencies.resume_data_access import ResumeDataAccess
    from hs_candidate_parsing.factories.candidate_parsing_workflow_factory import (
        CandidateParsingWorkflowFactory,
    )

    class ReadOnlyResumeDataAccess(ResumeDataAccess):
        def save_resume(self, resume_hash, existing_resume):
            print(f"    [SKIPPED] save_resume({resume_hash}) -- read-only mode")

        def save_resume_error(
            self, resume_hash, error_message, raw_output_field, raw_output=None
        ):
            print(f"    [SKIPPED] save_resume_error({resume_hash}) -- read-only mode")

    # Wrap db to look like HSDatabase for .resume attribute access
    class DBWrapper:
        """Mimics HSDatabase's attribute access pattern so code like
        `self.read_mongo_client.resume.find_one(...)` works."""

        def __init__(self, pymongo_db):
            self._db = pymongo_db

        def __getattr__(self, name):
            return self._db[name]

    wrapped_db = DBWrapper(db)

    def patched_create(self):
        from hs_gimme.s3.resume_storage import ResumeStorage

        resume_data_access = ReadOnlyResumeDataAccess(wrapped_db, wrapped_db)
        resume_storage = ResumeStorage(self.logging_service)
        resume_parser = self.resume_parsing_factory.create_resume_parser()
        print(
            "  [PATCHED] CandidateParsingWorkflow built with direct DB + read-only writes"
        )
        return CandidateParsingWorkflow(
            self.logging_service, resume_data_access, resume_storage, resume_parser
        )

    CandidateParsingWorkflowFactory.create_candidate_parsing_workflow = patched_create
    print("[OK] Patched CandidateParsingWorkflowFactory (direct DB, read-only)")


def patch_resume_error_capture():
    from hs_candidate_parsing.parse_resume_workflow.parse_application_resume_workflow import (
        ParseApplicationResumeWorkflow,
    )

    original_process = ParseApplicationResumeWorkflow.process

    def patched_process(
        self,
        candidate,
        use_existing_samurai=True,
        use_existing_parser_raw_output=True,
        process_log=None,
    ):
        try:
            return original_process(
                self,
                candidate,
                use_existing_samurai,
                use_existing_parser_raw_output,
                process_log,
            )
        except Exception as error:
            resume_workflow_state["error"] = error
            raise

    ParseApplicationResumeWorkflow.process = patched_process
    print("[OK] Patched resume workflow error capture")


# ---------------------------------------------------------------------------
# Debug logging monkey-patches (write step-by-step logs to disk)
# ---------------------------------------------------------------------------


def _init_debug_logger(debug_logs_dir):
    """Import and initialise the LocalDebugLogger (mounted into /home/app/)."""
    sys.path.insert(0, "/home/app")
    from local_debug_logger import LocalDebugLogger

    return LocalDebugLogger("candidate_parsing", output_dir=debug_logs_dir)


def patch_debug_logging(logger):
    """Monkey-patch pipeline classes to log intermediate results.

    Applied AFTER HS imports are available, BEFORE the pipeline runs.
    """
    _patch_llm_samurai_json_builder(logger)
    _patch_poppler_extractor(logger)
    _patch_ats_workflow(logger)
    _patch_resume_workflow(logger)
    _patch_hybrid_workflow(logger)
    print("[OK] Patched pipeline classes for debug logging")


def _patch_llm_samurai_json_builder(logger):
    """Intercept LLM input, raw output, and postprocessed output."""
    try:
        from hs_candidate_parsing.resume_parser.llm_parsing.llm_samurai_json_builder import (
            LLMSamuraiJsonBuilder,
        )
    except ImportError:
        print("  [WARN] Could not import LLMSamuraiJsonBuilder for debug logging")
        return

    # --- call_endpoint_stream: raw LLM output ---
    original_call = (
        LLMSamuraiJsonBuilder.call_endpoint_stream.__wrapped__
        if hasattr(LLMSamuraiJsonBuilder.call_endpoint_stream, "__wrapped__")
        else LLMSamuraiJsonBuilder.call_endpoint_stream
    )

    def patched_call_endpoint_stream(self, llm_input):
        logger.log_step(
            "llm_input",
            {
                "resume_as_text": llm_input,
                "input_length": len(llm_input),
            },
            summary=f"input_length={len(llm_input)} chars",
        )
        logger.log_raw_output("llm_input", llm_input)

        t0 = time.time()
        result = original_call(self, llm_input)
        elapsed = time.time() - t0
        generated_text, recall_flag, total_tokens = result

        logger.log_step(
            "llm_raw_output",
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

    LLMSamuraiJsonBuilder.call_endpoint_stream = patched_call_endpoint_stream

    # --- postprocess_llm_output: structured output after JSON repair ---
    original_postprocess = LLMSamuraiJsonBuilder.postprocess_llm_output

    def patched_postprocess(self, llm_output, resume_as_text, original_phrases):
        logger.log_step(
            "llm_pre_postprocess",
            {
                "raw_llm_output_length": len(llm_output),
                "raw_llm_output_preview": llm_output[:2000],
            },
        )
        result = original_postprocess(
            self, llm_output, resume_as_text, original_phrases
        )
        logger.log_step(
            "llm_postprocessed",
            {
                "samurai_json": result,
                "sources": result.get("sources") if isinstance(result, dict) else None,
                "experience_count": len(result.get("experience", []))
                if isinstance(result, dict)
                else None,
                "education_count": len(result.get("education", []))
                if isinstance(result, dict)
                else None,
            },
        )
        return result

    LLMSamuraiJsonBuilder.postprocess_llm_output = patched_postprocess

    # --- build_samurai_json: full orchestration ---
    original_build = LLMSamuraiJsonBuilder.build_samurai_json

    def patched_build(self, resume_as_text, original_phrases):
        logger.log_step(
            "llm_build_start",
            {
                "resume_text_length": len(resume_as_text),
                "phrases_count": len(original_phrases),
            },
        )
        result = original_build(self, resume_as_text, original_phrases)
        logger.log_step(
            "llm_build_result",
            {
                "samurai_json": result,
            },
        )
        return result

    LLMSamuraiJsonBuilder.build_samurai_json = patched_build
    print("  [PATCHED] LLMSamuraiJsonBuilder (input, raw output, postprocessed)")


def _patch_poppler_extractor(logger):
    """Intercept Poppler PDF extraction raw output."""
    try:
        from hs_candidate_parsing.resume_parser.pdf_parsing.resume_json_extractor_poppler import (
            ResumeJsonExtractorPoppler,
        )
    except ImportError:
        print("  [WARN] Could not import ResumeJsonExtractorPoppler for debug logging")
        return

    original_get_json = ResumeJsonExtractorPoppler.get_json_from_resume

    def patched_get_json(self, resume_bytes):
        logger.log_step(
            "poppler_input",
            {
                "resume_bytes_length": len(resume_bytes) if resume_bytes else 0,
            },
        )
        result = original_get_json(self, resume_bytes)
        page_count = len(result.get("pages", [])) if isinstance(result, dict) else None
        logger.log_step(
            "poppler_extraction",
            {
                "raw_output": result,
                "page_count": page_count,
            },
            summary=f"pages={page_count}",
        )
        return result

    ResumeJsonExtractorPoppler.get_json_from_resume = patched_get_json
    print("  [PATCHED] ResumeJsonExtractorPoppler (raw PDF extraction)")


def _patch_ats_workflow(logger):
    """Intercept ATS data extraction result."""
    try:
        from hs_candidate_parsing.parse_ats_crm_data_workflow.parse_application_ats_data_workflow import (
            ParseApplicationAtsDataWorkflow,
        )
    except ImportError:
        print(
            "  [WARN] Could not import ParseApplicationAtsDataWorkflow for debug logging"
        )
        return

    original_process = ParseApplicationAtsDataWorkflow.process

    def patched_process(self, application, process_log=None):
        logger.log_step(
            "ats_workflow_input",
            {
                "application_id": application.get("_id"),
                "has_ats_samurai": bool(application.get("ats_samurai")),
            },
        )
        t0 = time.time()
        result = original_process(self, application, process_log=process_log)
        elapsed = time.time() - t0
        samurai = (
            result.get("samurai_json") if result and isinstance(result, dict) else None
        )
        logger.log_step(
            "ats_workflow_result",
            {
                "elapsed_seconds": round(elapsed, 3),
                "samurai_json": samurai,
                "experience_count": len(samurai.get("experience", []))
                if samurai
                else 0,
                "education_count": len(samurai.get("education", [])) if samurai else 0,
                "sources": samurai.get("sources") if samurai else None,
            },
            summary=f"elapsed={elapsed:.1f}s",
        )
        return result

    ParseApplicationAtsDataWorkflow.process = patched_process
    print("  [PATCHED] ParseApplicationAtsDataWorkflow (ATS extraction)")

    # Also patch CRM variant if available
    try:
        from hs_candidate_parsing.parse_ats_crm_data_workflow.parse_crm_candidate_crm_data_workflow import (
            ParseCRMCandidateCRMDataWorkflow,
        )

        original_crm = ParseCRMCandidateCRMDataWorkflow.process

        def patched_crm_process(self, crm_candidate, process_log=None):
            logger.log_step(
                "crm_workflow_input",
                {
                    "candidate_id": crm_candidate.get("_id") if crm_candidate else None,
                },
            )
            t0 = time.time()
            result = original_crm(self, crm_candidate, process_log=process_log)
            elapsed = time.time() - t0
            samurai = (
                result.get("samurai_json")
                if result and isinstance(result, dict)
                else None
            )
            logger.log_step(
                "crm_workflow_result",
                {
                    "elapsed_seconds": round(elapsed, 3),
                    "samurai_json": samurai,
                },
            )
            return result

        ParseCRMCandidateCRMDataWorkflow.process = patched_crm_process
        print("  [PATCHED] ParseCRMCandidateCRMDataWorkflow (CRM extraction)")
    except ImportError:
        pass


def _patch_resume_workflow(logger):
    """Intercept resume parsing workflow result."""
    try:
        from hs_candidate_parsing.parse_resume_workflow.parse_application_resume_workflow import (
            ParseApplicationResumeWorkflow,
        )
    except ImportError:
        print(
            "  [WARN] Could not import ParseApplicationResumeWorkflow for debug logging"
        )
        return

    original_process = ParseApplicationResumeWorkflow.process

    def patched_process(
        self,
        candidate,
        use_existing_samurai=True,
        use_existing_parser_raw_output=True,
        process_log=None,
    ):
        logger.log_step(
            "resume_workflow_input",
            {
                "candidate_id": candidate.get("_id") if candidate else None,
                "use_existing_samurai": use_existing_samurai,
                "use_existing_parser_raw_output": use_existing_parser_raw_output,
            },
        )
        t0 = time.time()
        result = original_process(
            self,
            candidate,
            use_existing_samurai,
            use_existing_parser_raw_output,
            process_log,
        )
        elapsed = time.time() - t0
        samurai = (
            result.get("samurai_json") if result and isinstance(result, dict) else None
        )
        logger.log_step(
            "resume_workflow_result",
            {
                "elapsed_seconds": round(elapsed, 3),
                "samurai_json": samurai,
                "experience_count": len(samurai.get("experience", []))
                if samurai
                else 0,
                "education_count": len(samurai.get("education", [])) if samurai else 0,
                "sources": samurai.get("sources") if samurai else None,
            },
            summary=f"elapsed={elapsed:.1f}s",
        )
        return result

    ParseApplicationResumeWorkflow.process = patched_process
    print("  [PATCHED] ParseApplicationResumeWorkflow (resume parsing)")

    # Also patch CRM variant
    try:
        from hs_candidate_parsing.parse_resume_workflow.parse_crm_candidate_resume_workflow import (
            ParseCrmCandidateResumeWorkflow,
        )

        original_crm = ParseCrmCandidateResumeWorkflow.process

        def patched_crm(
            self,
            candidate,
            use_existing_samurai=True,
            use_existing_parser_raw_output=True,
            process_log=None,
        ):
            result = original_crm(
                self,
                candidate,
                use_existing_samurai,
                use_existing_parser_raw_output,
                process_log,
            )
            samurai = (
                result.get("samurai_json")
                if result and isinstance(result, dict)
                else None
            )
            logger.log_step("crm_resume_workflow_result", {"samurai_json": samurai})
            return result

        ParseCrmCandidateResumeWorkflow.process = patched_crm
        print("  [PATCHED] ParseCrmCandidateResumeWorkflow (CRM resume parsing)")
    except ImportError:
        pass


def _patch_hybrid_workflow(logger):
    """Intercept hybrid workflow to log merge decision and final output."""
    try:
        from hs_candidate_parsing.parse_resume_hybrid_workflow.parse_resume_hybrid_workflow import (
            ParseResumeHybridWorkflow,
        )
    except ImportError:
        print("  [WARN] Could not import ParseResumeHybridWorkflow for debug logging")
        return

    original_process = ParseResumeHybridWorkflow.process

    def patched_process(
        self,
        entity,
        use_existing_samurai=True,
        use_existing_parser_raw_output=True,
        process_log=None,
    ):
        logger.log_step(
            "hybrid_workflow_input",
            {
                "entity_id": entity.get("_id") if entity else None,
                "use_existing_samurai": use_existing_samurai,
                "use_existing_parser_raw_output": use_existing_parser_raw_output,
            },
        )
        t0 = time.time()
        result = original_process(
            self,
            entity,
            use_existing_samurai,
            use_existing_parser_raw_output,
            process_log,
        )
        elapsed = time.time() - t0

        samurai = (
            result.get("samurai_json") if result and isinstance(result, dict) else None
        )
        sources = samurai.get("sources", []) if samurai else []

        # Determine which merge path was taken based on sources
        has_ats = any("ats" in s.lower() for s in sources) if sources else False
        has_resume = (
            any("llm" in s.lower() or "resume" in s.lower() for s in sources)
            if sources
            else False
        )
        if has_ats and has_resume:
            merge_path = "ats_plus_resume"
        elif has_resume:
            merge_path = "resume_only"
        elif has_ats:
            merge_path = "ats_only"
        else:
            merge_path = "unknown"

        logger.log_step(
            "hybrid_workflow_result",
            {
                "elapsed_seconds": round(elapsed, 3),
                "merge_path": merge_path,
                "sources": sources,
                "samurai_json": samurai,
                "experience_count": len(samurai.get("experience", []))
                if samurai
                else 0,
                "education_count": len(samurai.get("education", [])) if samurai else 0,
            },
            summary=f"path={merge_path}, elapsed={elapsed:.1f}s",
        )
        logger.log_raw_output(
            "final_samurai_json",
            json.dumps(samurai, indent=2, default=str) if samurai else "(None)",
        )
        return result

    ParseResumeHybridWorkflow.process = patched_process
    print("  [PATCHED] ParseResumeHybridWorkflow (merge decision + final output)")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def json_serializer(obj):
    if isinstance(obj, datetime):
        return obj.isoformat()
    if hasattr(obj, "__str__"):
        return str(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


def print_samurai_summary(samurai_json, label=""):
    if not samurai_json:
        print(f"  {label}: (empty / None)")
        return

    sj = samurai_json
    sources = sj.get("sources", [])
    experience = sj.get("experience", [])
    education = sj.get("education", [])
    contact = sj.get("contact_info", {})
    parsing_error = sj.get("parsing_error")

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
    if parsing_error:
        print(f"    ERROR:      {parsing_error}")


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


# ---------------------------------------------------------------------------
# Trace ResumeMerger.choose_experience (why ATS vs llm_parser)
# ---------------------------------------------------------------------------


def print_choose_experience_trace(
    resume_parsed_application, ats_application, base_source_name
):
    """Mirror resume_merger.choose_experience with verbose diagnostics (stdout only)."""
    import datetime

    from hs_candidate_parsing.dependencies.resume_merger import add_source_to_experience
    from hs_gimme.constants.objects.application import Application
    from hs_gimme.constants.objects.samurai_json import (
        SamuraiExperienceItem,
        SamuraiJson,
    )

    resume_sj = resume_parsed_application.get(Application.SAMURAI_JSON) or {}
    resume_sources = resume_sj.get(SamuraiJson.SOURCES) or []
    if not resume_sources:
        print(
            "  [WARN] resume side samurai_json.sources is empty — merge uses SOURCES[0]; add_source may mis-tag."
        )
        resume_source_for_tag = "llm_parser"
    else:
        resume_source_for_tag = resume_sources[0]

    print("\n" + "=" * 60)
    print("ResumeMerger.choose_experience — INPUT SNAPSHOT")
    print("=" * 60)
    print(
        f"  Resume side tag (from samurai_json.sources[0]): {resume_source_for_tag!r}"
    )
    print(f"  ATS base_source_name (Application.ATS_SAMURAI): {base_source_name!r}")

    parsed_experiences = add_source_to_experience(
        resume_parsed_application,
        resume_source_for_tag,
    )
    ats_experiences = add_source_to_experience(ats_application, base_source_name)

    def _summarize(label, rows):
        print(f"\n  --- {label} (n={len(rows)}) ---")
        for i, ex in enumerate(rows[:12]):
            print(
                f"    [{i}] title={ex.get(SamuraiExperienceItem.TITLE)!r} "
                f"company={ex.get(SamuraiExperienceItem.COMPANY_NAME)!r} "
                f"start={ex.get(SamuraiExperienceItem.START_DATE)} "
                f"end={ex.get(SamuraiExperienceItem.END_DATE)} "
                f"has_desc={bool(ex.get(SamuraiExperienceItem.DESCRIPTION))}"
            )
        if len(rows) > 12:
            print(f"    ... {len(rows) - 12} more rows not shown")

    _summarize("Resume / LLM side (parsed_experiences)", parsed_experiences)
    _summarize("ATS side (ats_experiences)", ats_experiences)

    ats_has_details = any(
        ats_experience.get(SamuraiExperienceItem.DESCRIPTION, False)
        and ats_experience.get(SamuraiExperienceItem.TITLE, False)
        and ats_experience.get(SamuraiExperienceItem.COMPANY_NAME, False)
        for ats_experience in ats_experiences
    )

    ats_latest_date = (
        max(
            max(
                (
                    experience.get(SamuraiExperienceItem.END_DATE)
                    or datetime.datetime.min,
                    experience.get(SamuraiExperienceItem.START_DATE)
                    or datetime.datetime.min,
                )
            )
            for experience in ats_experiences
        )
        if ats_experiences
        else datetime.datetime.min
    )
    resume_latest_date = (
        max(
            max(
                (
                    experience.get(SamuraiExperienceItem.END_DATE)
                    or datetime.datetime.min,
                    experience.get(SamuraiExperienceItem.START_DATE)
                    or datetime.datetime.min,
                )
            )
            for experience in parsed_experiences
        )
        if parsed_experiences
        else datetime.datetime.min
    )

    cond_more_detailed = ats_has_details and len(ats_experiences) > len(
        parsed_experiences
    )
    cond_resume_empty = len(parsed_experiences) == 0
    cond_ats_gap_rule = len(parsed_experiences) < len(ats_experiences) - 2
    ats_has_more_experiences = (
        cond_more_detailed or cond_resume_empty or cond_ats_gap_rule
    )

    ats_is_more_recent = ats_latest_date and (
        not resume_latest_date or ats_latest_date >= resume_latest_date
    )

    chosen_ats = bool(
        ats_experiences and ats_has_more_experiences and ats_is_more_recent
    )

    print("\n" + "=" * 60)
    print("ResumeMerger.choose_experience — PREDICATES")
    print("=" * 60)
    print(
        f"  ats_has_details (any ATS row has description+title+company): {ats_has_details}"
    )
    print(f"  len(ats_experiences): {len(ats_experiences)}")
    print(f"  len(parsed_experiences): {len(parsed_experiences)}")
    print(f"  (ats_has_details AND len(ats) > len(resume)): {cond_more_detailed}")
    print(f"  (len(resume) == 0): {cond_resume_empty}")
    print(
        f"  (len(resume) < len(ats) - 2)  [4+ more ATS rows than resume]: {cond_ats_gap_rule}"
    )
    print(
        f"  => ats_has_more_experiences (OR of the three): {ats_has_more_experiences}"
    )
    print(f"  ats_latest_date (max of start/end across ATS rows): {ats_latest_date}")
    print(
        f"  resume_latest_date (max of start/end across resume rows): {resume_latest_date}"
    )
    print(
        f"  ats_is_more_recent (ats_latest and resume empty OR ats >= resume): {ats_is_more_recent}"
    )
    if not ats_experiences:
        print(
            "  [NOTE] len(ats_experiences)==0 → first conjunct fails; ATS never wins even if "
            "'ats_has_more_experiences' is True (e.g. from len(resume)==0 alone)."
        )
    if not parsed_experiences and ats_experiences:
        print(
            "  [NOTE] len(resume)==0 makes OR true; with non-empty ATS this lets ATS win if recency passes."
        )
    print(
        f"\n  effective_ats_wins (bool(ats list) AND ats_has_more_experiences AND ats_is_more_recent): {chosen_ats}"
    )
    print("\n  FINAL (same as production choose_experience return)")
    print(
        f"  => chosen side: {'ATS (ats_samurai)' if chosen_ats else 'Resume / llm_parser'}"
    )
    print("=" * 60)


def run_trace_experience_merge(args, db, application, actual_id, debug_logger):
    """Re-run ATS + resume paths and print why choose_experience picked a side."""
    print("\n" + "=" * 60)
    print("TRACE: Experience merge decision (read-only)")
    print("=" * 60)

    patch_env_config()
    patch_s3_retry()
    patch_candidate_parsing_workflow_factory(db)

    from hs_candidate_parsing.dependencies.constants import APPLICATION
    from hs_candidate_parsing.factories.parsing_dependencies_factory import (
        ParsingDependenciesFactory,
    )
    from hs_gimme.constants.objects.application import Application
    from hs_gimme.constants.objects.samurai_json import SamuraiJson
    from hs_gimme.logging_service.logging_service import LoggingService

    logging_service = LoggingService().bind(
        account_id=args.account_id,
        application_id=str(actual_id),
        debug_mode=True,
    )
    factory = ParsingDependenciesFactory(
        args.environment, args.account_id, logging_service
    )

    print("\n[TRACE] Running ParseApplicationAtsDataWorkflow …")
    ats_wf = factory._create_parse_ats_crm_data_workflow(APPLICATION)
    ats_entity = ats_wf.process(deepcopy(application))
    ats_sj = (ats_entity or {}).get(Application.SAMURAI_JSON) or {}
    print_samurai_summary(ats_sj, "ATS workflow output (samurai_json)")

    resume_entity = None
    print("\n[TRACE] Running ParseApplicationResumeWorkflow (PDF/S3 path) …")
    try:
        resume_wf = factory._create_parse_application_resume_workflow(APPLICATION)
        resume_entity = resume_wf.process(
            deepcopy(application),
            use_existing_samurai=False,
            use_existing_parser_raw_output=False,
        )
    except Exception as e:
        print(f"  [WARN] Resume workflow failed: {type(e).__name__}: {e}")
        if _is_s3_error(e) and not args.allow_resume_text_fallback:
            stop_for_pdf_input(e, debug_logger)
        print(
            "  [TRACE] Falling back to LLMSamuraiJsonBuilder on Mongo resume_as_text "
            "(approximates resume-side text path; may differ slightly from PDF/Poppler pipeline)."
        )
        current_sj = application.get(Application.SAMURAI_JSON) or {}
        resume_text, src = resolve_resume_text_for_fallback(db, application, current_sj)
        if not resume_text:
            print(
                "  [ERROR] No resume_as_text on application or resume collection — cannot build resume side."
            )
            return
        from hs_candidate_parsing.resume_parser.llm_parsing.llm_samurai_json_builder import (
            LLMSamuraiJsonBuilder,
        )

        builder = LLMSamuraiJsonBuilder(logging_service)
        sj = builder.build_samurai_json(resume_text, [])
        if not sj.get(SamuraiJson.SOURCES):
            sj[SamuraiJson.SOURCES] = ["llm_parser"]
        resume_entity = {Application.SAMURAI_JSON: sj}

    resume_sj = (resume_entity or {}).get(Application.SAMURAI_JSON) or {}
    print_samurai_summary(resume_sj, "Resume workflow output (samurai_json)")

    print_choose_experience_trace(resume_entity, ats_entity, Application.ATS_SAMURAI)

    if debug_logger:
        debug_logger.log_step(
            "trace_experience_merge",
            {
                "note": "choose_experience trace complete",
            },
        )


# ---------------------------------------------------------------------------
# S3 fallback — parse resume_as_text when PDF fetch fails
# ---------------------------------------------------------------------------


def _collect_exception_chain(exc):
    """Collect exc and all linked __cause__ / __context__ exceptions (dedup by id)."""
    stack = [exc]
    seen = set()
    out = []
    while stack:
        e = stack.pop()
        if e is None or id(e) in seen:
            continue
        seen.add(id(e))
        out.append(e)
        stack.append(getattr(e, "__cause__", None))
        stack.append(getattr(e, "__context__", None))
    return out


def _is_s3_error(exc):
    """Heuristically detect if an exception or its chain is S3/boto3 / resume storage related."""
    s3_indicators = [
        "s3",
        "nosuchkey",
        "nosuchbucket",
        "accessdenied",
        "nocredentialserror",
        "endpointconnectionerror",
        "botocoreerror",
        "incompleteread",
        "responsestreaming",
        "protocolerror",
        "get_file_from_bucket",
        "bucket",
        "resume_storage",
        "resumestorageexception",
        "failed to get resume for bucket",
        "clienterror",
        "connecttimeouterror",
    ]
    for e in _collect_exception_chain(exc):
        err_str = str(e).lower()
        err_type = type(e).__name__.lower()
        combined = f"{err_str} {err_type}"
        if any(indicator in combined for indicator in s3_indicators):
            return True
    return False


def stop_for_pdf_input(error, debug_logger=None):
    print(f"\n[PDF_INPUT_REQUIRED] PDF retrieval failed: {type(error).__name__}")
    print("[PDF_INPUT_REQUIRED] Ask the user to choose one option:")
    print(
        "[PDF_INPUT_REQUIRED] 1. Provide the full s3:// URI and rerun with --resume-s3-uri."
    )
    print(
        "[PDF_INPUT_REQUIRED] 2. Continue without PDF/Poppler using --allow-resume-text-fallback."
    )
    if debug_logger:
        debug_logger.log_step(
            "pdf_input_required",
            {
                "error_type": type(error).__name__,
                "options": ["resume_s3_uri", "resume_text_fallback"],
            },
        )
        debug_logger.finalize()
    raise SystemExit(2)


def _strip_resume_text(val):
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip()
    return ""


def resolve_resume_text_for_fallback(db, application, current_samurai):
    """Resolve plain resume text for LLM fallback: application samurai first, then resume collection."""
    from hs_gimme.constants.objects.application import Application, ResumeData
    from hs_gimme.constants.objects.samurai_json import SamuraiJson
    from hs_gimme.constants.resume import Resume
    from hs_gimme.hs_object_functions.application import get_selected_resume

    text = _strip_resume_text((current_samurai or {}).get(SamuraiJson.RESUME_AS_TEXT))
    if text:
        return text, "application.samurai_json.resume_as_text"

    selected = get_selected_resume(application) or {}
    resume_hash = application.get(Application.NEW_SELECTED_RESUME_HASH) or selected.get(
        ResumeData.HASH
    )
    if not resume_hash:
        return "", None

    doc = db["resume"].find_one({Resume.HASH: resume_hash})
    if not doc:
        return "", None

    sj = doc.get(Resume.SAMURAI_JSON) or {}
    text = _strip_resume_text(sj.get(SamuraiJson.RESUME_AS_TEXT))
    if text:
        return (
            text,
            f"MongoDB resume collection (hash={resume_hash}, samurai_json.resume_as_text)",
        )

    return "", None


def attempt_resume_text_fallback(
    db, application, current_samurai, logging_service, debug_logger=None
):
    """Fallback when S3 PDF fetch fails: parse resume text via LLM (Mongo-backed sources)."""
    resume_as_text, text_source = resolve_resume_text_for_fallback(
        db, application, current_samurai
    )
    if not resume_as_text:
        print(
            "[FALLBACK] No resume text found — tried application.samurai_json.resume_as_text"
        )
        print(
            "[FALLBACK]          and MongoDB resume.samurai_json for the selected resume hash."
        )
        return None

    print(f"\n{'=' * 60}")
    print(
        "[FALLBACK] S3 access failed — parsing resume text from MongoDB (no PDF fetch)"
    )
    print(f"[FALLBACK] Text source: {text_source}")
    print(f"[FALLBACK] resume text length: {len(resume_as_text)} chars")
    print(
        "[FALLBACK] Skipping S3 PDF + Poppler; LLM runs on this text, then ATS + ResumeMerger."
    )
    print(f"{'=' * 60}")

    if debug_logger:
        debug_logger.log_step(
            "s3_fallback_started",
            {
                "resume_as_text_length": len(resume_as_text),
                "text_source": text_source,
                "reason": "S3 access failed — LLM parse from Mongo-backed resume text",
            },
        )

    try:
        from hs_candidate_parsing.resume_parser.llm_parsing.llm_samurai_json_builder import (
            LLMSamuraiJsonBuilder,
        )

        builder = LLMSamuraiJsonBuilder(logging_service)
        samurai_json = builder.build_samurai_json(resume_as_text, [])

        if debug_logger:
            debug_logger.log_step(
                "s3_fallback_llm_result",
                {
                    "samurai_json": samurai_json,
                    "experience_count": len(samurai_json.get("experience", []))
                    if isinstance(samurai_json, dict)
                    else 0,
                    "education_count": len(samurai_json.get("education", []))
                    if isinstance(samurai_json, dict)
                    else 0,
                },
            )

        print("\n[OK] Fallback LLM parsing completed (resume_as_text only)")
        return samurai_json

    except Exception as fallback_err:
        print(
            f"[ERROR] Fallback LLM parsing also failed: {type(fallback_err).__name__}: {fallback_err}"
        )
        import traceback

        traceback.print_exc()
        if debug_logger:
            debug_logger.log_step(
                "s3_fallback_error",
                {
                    "error_type": type(fallback_err).__name__,
                    "error_message": str(fallback_err),
                },
            )
        return None


def complete_fallback_with_hybrid_merge(
    factory, application, llm_samurai_json, logging_service, debug_logger=None
):
    """
    After S3 failure, we only have plain resume text → LLM samurai_json. That is not equivalent to
    ParseResumeHybridWorkflow unless we also run ATS/CRM parsing and ResumeMerger.

    This mirrors the merge branch of ParseResumeHybridWorkflow (ATS + resume side + merge + field limits).
    Still skipped vs production: S3 PDF fetch and Poppler layout extraction (input text is Mongo resume_as_text).
    """
    from copy import deepcopy

    from hs_brainme.error_handling.exceptions import DeadEndError
    from hs_candidate_parsing.dependencies.constants import APPLICATION
    from hs_candidate_parsing.dependencies.resume_merger import (
        ResumeMerger,
        add_source_to_education,
        add_source_to_experience,
    )
    from hs_candidate_parsing.dependencies.samurai_field_limiter import (
        apply_field_limits,
    )
    from hs_gimme.constants.objects.application import Application
    from hs_gimme.constants.objects.samurai_json import SamuraiJson

    hybrid_wf = factory.get_parse_resume_workflow(APPLICATION)
    ats_wf = factory._create_parse_ats_crm_data_workflow(APPLICATION)

    parsed_ats_crm_entity = ats_wf.process(deepcopy(application), process_log=None)

    parsed_resume_entity = deepcopy(application)
    sj = dict(llm_samurai_json) if llm_samurai_json else {}
    if not sj.get(SamuraiJson.SOURCES):
        sj[SamuraiJson.SOURCES] = ["llm_parser"]
    parsed_resume_entity[Application.SAMURAI_JSON] = sj

    # Same tagging as ParseResumeHybridWorkflow.process after parse_resume_workflow returns
    source_tag = Application.ATS_SAMURAI
    add_source_to_education(parsed_resume_entity, source_tag)
    add_source_to_experience(parsed_resume_entity, source_tag)

    if debug_logger:
        debug_logger.log_step(
            "s3_fallback_pre_merge",
            {
                "resume_side_valid": hybrid_wf._is_valid_resume(
                    parsed_resume_entity.get(Application.SAMURAI_JSON)
                ),
                "ats_side_valid": bool(
                    parsed_ats_crm_entity
                    and hybrid_wf._is_valid_resume(
                        parsed_ats_crm_entity.get(Application.SAMURAI_JSON)
                    )
                ),
            },
        )

    sam_resume = parsed_resume_entity.get(Application.SAMURAI_JSON)
    sam_ats = (
        parsed_ats_crm_entity.get(Application.SAMURAI_JSON)
        if parsed_ats_crm_entity
        else None
    )

    if (
        parsed_resume_entity
        and parsed_ats_crm_entity
        and hybrid_wf._is_valid_resume(sam_resume)
        and hybrid_wf._is_valid_resume(sam_ats)
    ):
        print(
            "[FALLBACK] Running ResumeMerger (text-LLM resume side + ATS side) + apply_field_limits"
        )
        logging_service.info(
            "ResumeMerger (S3 fallback: Mongo text → LLM, then merge with ATS)"
        )
        merged_entity = ResumeMerger.merge_resume_data(
            parsed_resume_entity, parsed_ats_crm_entity, Application.ATS_SAMURAI
        )
        apply_field_limits(merged_entity.get(Application.SAMURAI_JSON), logging_service)
        out = merged_entity.get(Application.SAMURAI_JSON)
        if debug_logger:
            debug_logger.log_step("s3_fallback_hybrid_merged", {"samurai_json": out})
        return out

    if parsed_resume_entity and hybrid_wf._is_valid_resume(sam_resume):
        print(
            "[FALLBACK] ATS side not usable — using text-LLM samurai_json only (+ field limits)"
        )
        apply_field_limits(sam_resume, logging_service)
        if debug_logger:
            debug_logger.log_step(
                "s3_fallback_resume_side_only", {"samurai_json": sam_resume}
            )
        return sam_resume

    if parsed_ats_crm_entity and hybrid_wf._is_valid_resume(sam_ats):
        print(
            "[FALLBACK] Text-LLM resume side not usable — using ATS samurai_json only (+ field limits)"
        )
        apply_field_limits(sam_ats, logging_service)
        if debug_logger:
            debug_logger.log_step(
                "s3_fallback_ats_side_only", {"samurai_json": sam_ats}
            )
        return sam_ats

    raise DeadEndError(
        "no resume is usable (S3 fallback: after text LLM + ATS merge attempt)"
    )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def parse_args():
    parser = argparse.ArgumentParser(
        description="Debug candidate parsing for a specific Application"
    )
    parser.add_argument("--account-id", required=True)
    parser.add_argument("--application-id", required=True)
    parser.add_argument("--environment", required=True)
    parser.add_argument("--cell", required=True)
    parser.add_argument("--host", default=None, help="MongoDB host override")
    parser.add_argument("--username", default=None, help="MongoDB username override")
    parser.add_argument(
        "--skip-resume-parsing", action="store_true", help="ATS-only, skip resume/LLM"
    )
    parser.add_argument(
        "--resume-s3-uri",
        help="Override the selected resume locator in memory with a full s3:// URI",
    )
    parser.add_argument(
        "--allow-resume-text-fallback",
        action="store_true",
        help="Explicitly continue with Mongo resume_as_text when PDF retrieval fails",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Fetch and display, no re-parsing"
    )
    parser.add_argument(
        "--trace-experience-merge",
        action="store_true",
        help="Re-run ATS + resume workflows and print ResumeMerger.choose_experience predicates (why ATS vs llm_parser). Exits after trace.",
    )
    parser.add_argument(
        "--save-output", default=None, help="Save result samurai_json to file"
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

    # --- Phase 1: Set env vars BEFORE HS imports ---
    print("\n" + "=" * 60)
    print("Phase 1: Setting environment variables")
    print("=" * 60)
    setup_env(args.environment, args.cell, password, username, host)
    print(f"[OK] Env vars set for {args.environment}/{args.cell}")
    preseed_hs_config()

    # --- Phase 2: Connect to the local seeded MongoDB ---
    print("\n" + "=" * 60)
    print("Phase 2: Connecting to local seeded MongoDB")
    print("=" * 60)
    db_name = f"{args.account_id}_{args.environment}"
    db = connect_mongo_direct(host, username, password, db_name)
    patch_hs_mongo_to_local()

    # --- Phase 3: Find application ---
    print("\n" + "=" * 60)
    print(f"Phase 3: Fetching Application {args.application_id}")
    print("=" * 60)
    application, method = find_application(db, args.application_id)
    if not application:
        print(f"[ERROR] Application '{args.application_id}' not found")
        sys.exit(1)
    actual_id = application.get("_id")
    if method != "_id (exact)":
        print(f"  Found via {method}: actual _id = {actual_id}")
    print(f"[OK] Found Application: {actual_id}")
    if args.resume_s3_uri:
        try:
            bucket = apply_resume_s3_uri(application, args.resume_s3_uri)
        except ValueError as error:
            print(f"[ERROR] Invalid --resume-s3-uri: {error}")
            sys.exit(2)
        print(f"[OK] Using user-provided resume S3 location from bucket: {bucket}")

    # Log the fetched application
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

    # --- Show current state ---
    print("\n" + "=" * 60)
    print("BEFORE re-parsing")
    print("=" * 60)

    # Now safe to import HS modules (env vars are set)
    from hs_gimme.constants.objects.application import Application

    current_samurai = application.get(Application.SAMURAI_JSON)
    print_samurai_summary(current_samurai, "samurai_json")
    has_ats = bool(application.get(Application.ATS_SAMURAI))
    has_attachments = bool(application.get(Application.NEW_ATTACHMENTS))
    print(f"\n  Has ATS samurai:  {has_ats}")
    print(f"  Has attachments:  {has_attachments}")

    if debug_logger:
        debug_logger.log_step(
            "before_state",
            {
                "samurai_json": current_samurai,
                "has_ats_samurai": has_ats,
                "has_attachments": has_attachments,
            },
        )

    patch_resume_error_capture()

    if args.trace_experience_merge:
        run_trace_experience_merge(args, db, application, actual_id, debug_logger)
        if debug_logger:
            debug_logger.finalize()
        return

    if args.dry_run:
        print("\n[DRY RUN] Skipping re-parsing.")
        print(json.dumps(current_samurai, indent=2, default=json_serializer))
        if args.save_output:
            with open(args.save_output, "w") as f:
                json.dump(current_samurai, f, indent=2, default=json_serializer)
            print(f"[OK] Saved to {args.save_output}")
        if debug_logger:
            debug_logger.finalize()
        return

    # --- Phase 4: Patch factory to use our DB ---
    print("\n" + "=" * 60)
    print("Phase 4: Patching pipeline for read-only mode")
    print("=" * 60)
    patch_env_config()
    patch_sagemaker_endpoint_names(args.environment, args.cell)
    patch_s3_retry()
    patch_candidate_parsing_workflow_factory(db)
    if debug_logger:
        patch_debug_logging(debug_logger)

    # --- Phase 5: Build the pipeline via the factory (as designed) ---
    print("\n" + "=" * 60)
    print("Phase 5: Building parsing pipeline")
    print("=" * 60)

    from hs_candidate_parsing.dependencies.constants import APPLICATION
    from hs_candidate_parsing.factories.parsing_dependencies_factory import (
        ParsingDependenciesFactory,
    )
    from hs_gimme.logging_service.logging_service import LoggingService

    logging_service = LoggingService().bind(
        account_id=args.account_id,
        application_id=str(actual_id),
        debug_mode=True,
    )

    factory = ParsingDependenciesFactory(
        args.environment, args.account_id, logging_service
    )
    hybrid_wf = factory.get_parse_resume_workflow(APPLICATION)
    print("[OK] ParseResumeHybridWorkflow ready")

    # --- Phase 6: Run ---
    print("\n" + "=" * 60)
    if args.skip_resume_parsing:
        print("Phase 6: Running ATS-only parsing")
    else:
        print("Phase 6: Running full ParseResumeHybridWorkflow")
    print("=" * 60)

    new_samurai = None
    used_fallback = False

    try:
        app_copy = deepcopy(application)
        if args.skip_resume_parsing:
            ats_wf = factory._create_parse_ats_crm_data_workflow(APPLICATION)
            ats_result = ats_wf.process(app_copy)
            new_samurai = (
                ats_result.get(Application.SAMURAI_JSON) if ats_result else None
            )
            print("\n[OK] ATS-only parsing completed")
        else:
            result = hybrid_wf.process(
                app_copy,
                use_existing_samurai=False,
                use_existing_parser_raw_output=False,
            )
            new_samurai = result.get(Application.SAMURAI_JSON) if result else None
            swallowed_resume_error = resume_workflow_state["error"]
            if swallowed_resume_error and _is_s3_error(swallowed_resume_error):
                if not args.allow_resume_text_fallback:
                    stop_for_pdf_input(swallowed_resume_error, debug_logger)
                print(
                    "\n[INFO] Hybrid workflow caught an S3 / resume storage failure "
                    "and returned without resume parsing — attempting Mongo text fallback..."
                )
                llm_only_samurai = attempt_resume_text_fallback(
                    db,
                    application,
                    current_samurai,
                    logging_service,
                    debug_logger=debug_logger,
                )
                if llm_only_samurai is not None:
                    used_fallback = True
                    new_samurai = complete_fallback_with_hybrid_merge(
                        factory,
                        application,
                        llm_only_samurai,
                        logging_service,
                        debug_logger=debug_logger,
                    )
            print("\n[OK] Full parsing completed")
    except Exception as e:
        print(f"\n[ERROR] Parsing failed: {type(e).__name__}: {e}")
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

        if _is_s3_error(e):
            if not args.allow_resume_text_fallback:
                stop_for_pdf_input(e, debug_logger)
            print(
                "\n[INFO] Detected S3 / resume storage failure — attempting Mongo text fallback..."
            )
            llm_only_samurai = attempt_resume_text_fallback(
                db,
                application,
                current_samurai,
                logging_service,
                debug_logger=debug_logger,
            )
            if llm_only_samurai is None:
                print("[ERROR] Fallback also failed. Exiting.")
                if debug_logger:
                    debug_logger.finalize()
                sys.exit(1)
            used_fallback = True
            # Full *merge* semantics without PDF: ATS workflow + ResumeMerger + field limits
            try:
                new_samurai = complete_fallback_with_hybrid_merge(
                    factory,
                    application,
                    llm_only_samurai,
                    logging_service,
                    debug_logger=debug_logger,
                )
            except Exception as merge_err:
                print(
                    f"\n[WARN] Hybrid merge after text-LLM fallback failed: {type(merge_err).__name__}: {merge_err}"
                )
                print("  Using text-LLM samurai_json only (no ATS merge).")
                import traceback

                traceback.print_exc()
                new_samurai = llm_only_samurai
                if debug_logger:
                    debug_logger.log_step(
                        "s3_fallback_merge_error",
                        {
                            "error_type": type(merge_err).__name__,
                            "error_message": str(merge_err),
                        },
                    )
        else:
            if debug_logger:
                debug_logger.finalize()
            sys.exit(1)

    # --- Results ---
    print("\n" + "=" * 60)
    print("AFTER re-parsing")
    print("=" * 60)
    if used_fallback:
        print(
            "\n  *** FALLBACK MODE (no S3 PDF): Mongo resume_as_text → LLM + ATS parse + ResumeMerger ***"
        )
        print("  *** Poppler PDF layout extraction was NOT run (no PDF bytes). ***")
        print(
            "  *** Text source: application.samurai_json and/or resume collection ***\n"
        )
    print_samurai_summary(new_samurai, "samurai_json")

    # --- Diff ---
    print("\n" + "=" * 60)
    print("Diff Summary")
    print("=" * 60)
    old_exp = len((current_samurai or {}).get("experience", []))
    new_exp = len((new_samurai or {}).get("experience", []))
    old_edu = len((current_samurai or {}).get("education", []))
    new_edu = len((new_samurai or {}).get("education", []))
    old_src = (current_samurai or {}).get("sources", [])
    new_src = (new_samurai or {}).get("sources", [])
    print(
        f"  Experience: {old_exp} -> {new_exp} {'(CHANGED)' if old_exp != new_exp else '(same)'}"
    )
    print(
        f"  Education:  {old_edu} -> {new_edu} {'(CHANGED)' if old_edu != new_edu else '(same)'}"
    )
    print(
        f"  Sources:    {old_src} -> {new_src} {'(CHANGED)' if old_src != new_src else '(same)'}"
    )

    if args.save_output and new_samurai:
        with open(args.save_output, "w") as f:
            json.dump(new_samurai, f, indent=2, default=json_serializer)
        print(f"\n[OK] Saved to {args.save_output}")

    print("\n" + "=" * 60)
    print("Full samurai_json (result)")
    print("=" * 60)
    print(json.dumps(new_samurai, indent=2, default=json_serializer))

    # --- Finalize debug logs ---
    if debug_logger:
        debug_logger.log_step(
            "final_output",
            {
                "samurai_json": new_samurai,
            },
        )
        debug_logger.finalize()


if __name__ == "__main__":
    main()
