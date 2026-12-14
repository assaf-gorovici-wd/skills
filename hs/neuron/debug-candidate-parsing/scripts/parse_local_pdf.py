#!/usr/bin/env python3
"""
Parse a local PDF resume to samurai_json using the same stack as production:
Poppler extraction + LLM (LLMResumeParser). Intended to run inside the
candidate-parsing Docker image (no MongoDB).

Usage (inside container):
    mkdir -p /tmp/model_manager && python /home/app/parse_local_pdf.py \\
        --pdf-path /data/English\\ CV.pdf \\
        --output /tmp/out/english_cv_samurai.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime


def _apply_resume_parser_sagemaker_env_fallback(environment: str) -> None:
    """Match debug_application.py: production_de targets US resume parser endpoint."""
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


def patch_env_config() -> None:
    """Patch get_models_path — same as debug_application.py (HS YAML Jinja may be unset in Docker)."""
    import hs_gimme.env_config as env_config

    env_config.get_models_path = lambda manager=True, service_name=None: (
        "/tmp/model_manager"
    )
    print("[OK] Patched get_models_path -> /tmp/model_manager")


def preseed_hs_config() -> None:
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


def setup_local_env(environment: str, cell: str) -> None:
    os.environ["HIREDSCORE_ENVIRONMENT"] = environment
    os.environ["HIREDSCORE_CELL"] = cell
    os.environ.setdefault("HS_CONFIGURATION_FOLDER", "/opt/HSConfiguration")
    os.environ.setdefault("USE_IRSA_FOR_AWS_S3_ACCESS", "true")
    os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    _apply_resume_parser_sagemaker_env_fallback(environment)


def json_serializer(obj):
    if isinstance(obj, datetime):
        return obj.isoformat()
    if hasattr(obj, "__str__"):
        return str(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


def parse_args():
    p = argparse.ArgumentParser(
        description="Parse a local PDF to samurai_json (Poppler + LLM, no MongoDB)"
    )
    p.add_argument("--pdf-path", required=True, help="Path to PDF inside the container")
    p.add_argument("--output", required=True, help="Path to write samurai_json JSON")
    p.add_argument(
        "--environment",
        default="production",
        help="HIREDSCORE_ENVIRONMENT (default: production)",
    )
    p.add_argument("--cell", default="0000", help="HIREDSCORE_CELL (default: 0000)")
    return p.parse_args()


def main():
    args = parse_args()

    setup_local_env(args.environment, args.cell)
    preseed_hs_config()
    patch_env_config()

    pdf_path = args.pdf_path
    if not os.path.isfile(pdf_path):
        print(f"[ERROR] PDF not found: {pdf_path}")
        sys.exit(1)

    with open(pdf_path, "rb") as f:
        resume_bytes = f.read()
    if not resume_bytes:
        print("[ERROR] PDF is empty")
        sys.exit(1)

    print(f"[OK] Read {len(resume_bytes)} bytes from {pdf_path}")

    from hs_candidate_parsing.resume_parser.llm_parsing.llm_resume_parser import (
        LLMResumeParser,
    )
    from hs_gimme.logging_service.logging_service import LoggingService

    logging_service = LoggingService().bind(
        account_id="local_pdf_debug",
        application_id="parse_local_pdf",
        debug_mode=True,
    )
    parser = LLMResumeParser(logging_service=logging_service)

    result = parser.safe_parse_resume(
        resume_bytes=resume_bytes,
        request_id="parse_local_pdf",
    )

    if "error" in result:
        err = result["error"]
        print(f"[ERROR] Parsing failed: {type(err).__name__}: {err}")
        sys.exit(1)

    samurai = result.get("samurai_json")
    if not samurai:
        print("[ERROR] No samurai_json in parser result")
        sys.exit(1)

    out_dir = os.path.dirname(os.path.abspath(args.output))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(samurai, f, indent=2, default=json_serializer)
    print(f"[OK] Wrote samurai_json to {args.output}")


if __name__ == "__main__":
    main()
