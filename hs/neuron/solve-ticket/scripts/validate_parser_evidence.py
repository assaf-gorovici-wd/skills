#!/usr/bin/env python3
"""Validate parser debug artifacts and their field-level review ledger."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

PIPELINE_STAGES = {
    "req_parser": {
        "llm_input": ("*_llm_input.json", "llm_input.raw.txt"),
        "llm_raw_output": (
            "*_llm_tgi_output.json",
            "*_llm_raw_output.json",
            "llm_raw_output.raw.txt",
        ),
        "llm_postprocessed": ("*_llm_postprocessed.json",),
        "parsing_result": ("*_parsing_result.json", "*_parsing_workflow_result.json"),
        "enrichment_result": ("*_enrichment_result.json",),
        "final_output": ("*_final_output.json",),
        "summary": ("_summary.json",),
    },
    "candidate_parser": {
        "llm_input": ("*_llm_input.json", "llm_input.raw.txt"),
        "llm_raw_output": ("*_llm_raw_output.json", "llm_raw_output.raw.txt"),
        "llm_postprocessed": ("*_llm_postprocessed.json",),
        "ats_result": ("*_ats_workflow_result.json",),
        "resume_result": (
            "*_resume_workflow_result.json",
            "*_s3_fallback_llm_result.json",
        ),
        "hybrid_merge_result": (
            "*_hybrid_workflow_result.json",
            "*_s3_fallback_hybrid_merged.json",
        ),
        "final_output": ("*_final_output.json",),
        "summary": ("_summary.json",),
    },
    "application_enrichment": {
        "processor_start": ("*_processor_start.json",),
        "enricher_dag_start": ("*_topology_*_start.json",),
        "processor_done": ("*_processor_done.json", "processor_done.json"),
        "final_output": (
            "*_final_enriched_output.json",
            "final_enriched_output.json",
        ),
        "summary": ("_summary.json",),
    },
}


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def select_artifact(run_dir: Path, patterns: tuple[str, ...]) -> Path | None:
    candidates: list[Path] = []
    for pattern in patterns:
        candidates.extend(path for path in run_dir.glob(pattern) if path.is_file())
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_mtime)


def artifact_record(path: Path) -> dict[str, object]:
    stat = path.stat()
    return {
        "path": str(path),
        "size_bytes": stat.st_size,
        "modified_at_epoch": stat.st_mtime,
        "sha256": digest(path),
    }


def validate_contract(contract: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    pipeline = contract.get("pipeline")
    if not isinstance(pipeline, str) or pipeline not in PIPELINE_STAGES:
        errors.append(f"unsupported pipeline: {pipeline!r}")
    target_fields = contract.get("target_fields")
    if (
        not target_fields
        or not isinstance(target_fields, list)
        or not all(isinstance(field, str) and field.strip() for field in target_fields)
    ):
        errors.append("target_fields must be a non-empty list of strings")
    if pipeline == "application_enrichment":
        enrichers = contract.get("target_enrichers")
        if (
            not enrichers
            or not isinstance(enrichers, list)
            or not all(isinstance(name, str) and name.strip() for name in enrichers)
        ):
            errors.append(
                "target_enrichers must be a non-empty list for application_enrichment"
            )
    return errors


def validate_execution(
    receipt: dict[str, Any], contract: dict[str, Any]
) -> tuple[dict[str, object], list[str]]:
    errors = validate_contract(contract)
    pipeline = contract.get("pipeline")
    stages: dict[str, object] = {}
    if receipt.get("pipeline") != pipeline:
        errors.append("receipt pipeline does not match the evidence contract")
    if receipt.get("exit_code") != 0:
        errors.append(f"debug command exited with {receipt.get('exit_code')!r}")

    run_dir_value = receipt.get("debug_run_dir")
    if not isinstance(run_dir_value, str) or not run_dir_value:
        errors.append("execution receipt does not identify a fresh debug run directory")
        return stages, errors

    run_dir = Path(run_dir_value)
    if not run_dir.is_dir():
        errors.append(f"debug run directory does not exist: {run_dir}")
        return stages, errors

    started_at = receipt.get("started_at_epoch")
    if not isinstance(started_at, (int, float)):
        errors.append("execution receipt is missing started_at_epoch")
        return stages, errors

    pipeline_stages = (
        PIPELINE_STAGES.get(pipeline, {}) if isinstance(pipeline, str) else {}
    )
    for stage, patterns in pipeline_stages.items():
        artifact = select_artifact(run_dir, patterns)
        if artifact is None:
            errors.append(f"missing required stage artifact: {stage}")
            continue
        record = artifact_record(artifact)
        if record["size_bytes"] == 0:
            errors.append(f"required stage artifact is empty: {stage}")
        if record["modified_at_epoch"] < started_at - 5:
            errors.append(f"required stage artifact is stale: {stage}")
        stages[stage] = record

    if pipeline == "application_enrichment":
        target_enrichers = contract.get("target_enrichers")
        if not isinstance(target_enrichers, list):
            target_enrichers = []
        for enricher in target_enrichers:
            stage_prefix = f"enricher:{enricher}"
            error_artifact = select_artifact(
                run_dir,
                (
                    f"*_enricher_{enricher}_error.json",
                    f"enricher_{enricher}_error.json",
                ),
            )
            if error_artifact is not None:
                errors.append(f"target enricher failed: {enricher}")
                stages[f"{stage_prefix}:error"] = artifact_record(error_artifact)
                continue
            for suffix, patterns in (
                (
                    "input",
                    (
                        f"*_enricher_{enricher}_prepare_data.json",
                        f"enricher_{enricher}_prepare_data.json",
                    ),
                ),
                (
                    "result",
                    (
                        f"*_enricher_{enricher}_result.json",
                        f"enricher_{enricher}_result.json",
                    ),
                ),
            ):
                artifact = select_artifact(run_dir, patterns)
                stage = f"{stage_prefix}:{suffix}"
                if artifact is None:
                    errors.append(f"missing required target enricher artifact: {stage}")
                    continue
                record = artifact_record(artifact)
                if record["size_bytes"] == 0:
                    errors.append(
                        f"required target enricher artifact is empty: {stage}"
                    )
                if record["modified_at_epoch"] < started_at - 5:
                    errors.append(
                        f"required target enricher artifact is stale: {stage}"
                    )
                stages[stage] = record
    return stages, errors


def validate_review(review_ledger: Path | None, stages: dict[str, object]) -> list[str]:
    if review_ledger is None:
        return []
    try:
        ledger = load_json(review_ledger)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        return [f"cannot read evidence review ledger: {error}"]

    entries = ledger.get("entries")
    if not isinstance(entries, list):
        return ["evidence review ledger must contain an entries list"]

    reviewed_stages: set[str] = set()
    errors: list[str] = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(f"review entry {index} must be an object")
            continue
        stage = entry.get("stage")
        artifact = entry.get("artifact")
        target_fields = entry.get("target_fields")
        observation = entry.get("observation")
        conclusion = entry.get("conclusion")
        if not isinstance(stage, str) or stage not in stages:
            errors.append(f"review entry {index} has an unknown stage")
            continue
        expected_path = stages[stage]["path"]
        if artifact != expected_path:
            errors.append(f"review entry {index} does not cite the stage artifact")
        if not isinstance(target_fields, list) or not target_fields:
            errors.append(f"review entry {index} has no target_fields")
        if not isinstance(observation, str) or not observation.strip():
            errors.append(f"review entry {index} has no observation")
        if not isinstance(conclusion, str) or not conclusion.strip():
            errors.append(f"review entry {index} has no conclusion")
        reviewed_stages.add(stage)

    missing_stages = set(stages) - reviewed_stages
    for stage in sorted(missing_stages):
        errors.append(f"evidence review did not cover stage: {stage}")
    return errors


def write_manifest(path: Path, manifest: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate parser debug artifacts and their review ledger."
    )
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--review-ledger", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    errors: list[str] = []
    try:
        receipt = load_json(args.receipt)
        contract = load_json(args.contract)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        write_manifest(args.manifest, {"valid": False, "errors": [str(error)]})
        return 1

    stages, execution_errors = validate_execution(receipt, contract)
    errors.extend(execution_errors)
    errors.extend(validate_review(args.review_ledger, stages))
    manifest: dict[str, object] = {
        "schema_version": 1,
        "pipeline": contract.get("pipeline"),
        "receipt": str(args.receipt),
        "contract": str(args.contract),
        "review_ledger": str(args.review_ledger) if args.review_ledger else None,
        "stages": stages,
        "errors": errors,
        "valid": not errors,
    }
    write_manifest(args.manifest, manifest)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
