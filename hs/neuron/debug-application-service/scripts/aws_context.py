#!/usr/bin/env python3
"""Resolve and validate AWS routing for local HiredScore debug skills."""

import argparse
import json
import os
import re
import subprocess
from dataclasses import asdict, dataclass

LEGACY_CELL = "0000"
LEGACY_AWS_ACCOUNT_ID = "749425658711"
CELL_SERVICES_AWS_ACCOUNT_ID = "992382387429"
DEFAULT_AWS_REGION = "us-east-1"
DEFAULT_AWS_PROFILE = "default"
VALUE_PATTERN = re.compile(r"^[a-z0-9_]+$")
CELL_PATTERN = re.compile(r"^\d{4}$")
MODEL_NAME_PATTERN = re.compile(r"^[A-Za-z0-9-]+$")


@dataclass(frozen=True)
class AwsContext:
    data_sync_profile: str
    ecr_profile: str
    runtime_profile: str
    expected_runtime_account_id: str
    endpoint_naming_mode: str
    region: str


def resolve_runtime_aws_context(environment, cell):
    """Resolve AWS profiles, account, and endpoint naming from environment and cell."""
    if not VALUE_PATTERN.fullmatch(environment):
        raise ValueError(
            "environment must contain only lowercase letters, digits, and underscores"
        )
    if not CELL_PATTERN.fullmatch(cell):
        raise ValueError("cell must be a four-digit ID")

    is_legacy = cell == LEGACY_CELL
    return AwsContext(
        data_sync_profile=os.environ.get(
            "HS_DATASYNC_AWS_PROFILE", DEFAULT_AWS_PROFILE
        ),
        ecr_profile=os.environ.get("HS_DEBUG_ECR_AWS_PROFILE", DEFAULT_AWS_PROFILE),
        runtime_profile=os.environ.get(
            "HS_DEBUG_RUNTIME_AWS_PROFILE",
            DEFAULT_AWS_PROFILE if is_legacy else environment,
        ),
        expected_runtime_account_id=os.environ.get(
            "HS_DEBUG_EXPECTED_AWS_ACCOUNT_ID",
            LEGACY_AWS_ACCOUNT_ID if is_legacy else CELL_SERVICES_AWS_ACCOUNT_ID,
        ),
        endpoint_naming_mode="legacy" if is_legacy else "cell",
        region=os.environ.get("AWS_DEFAULT_REGION", DEFAULT_AWS_REGION),
    )


def apply_runtime_aws_context(environment, cell):
    """Apply the resolved runtime profile and region before importing HS modules."""
    context = resolve_runtime_aws_context(environment, cell)
    os.environ["AWS_PROFILE"] = context.runtime_profile
    os.environ["AWS_DEFAULT_REGION"] = context.region
    return context


def build_sagemaker_endpoint_name(environment, cell, model_name):
    """Build the SageMaker endpoint name for a legacy or cell-based runtime."""
    if not MODEL_NAME_PATTERN.fullmatch(model_name):
        raise ValueError("model_name must contain only letters, digits, and hyphens")
    context = resolve_runtime_aws_context(environment, cell)
    environment_name = environment.replace("_", "-")
    if context.endpoint_naming_mode == "legacy":
        return f"{environment_name}-{model_name}"
    return f"{environment_name}-{cell}-{model_name}"


def patch_sagemaker_endpoint_names(environment, cell):
    """Patch hs_models to use the endpoint naming mode selected by the AWS context."""
    from hs_models.utils.sagemaker_model_utils import SageMakerUtils

    context = resolve_runtime_aws_context(environment, cell)

    def patched_post_init(self):
        self.cell = cell if context.endpoint_naming_mode == "cell" else ""

    SageMakerUtils.__post_init__ = patched_post_init
    print(f"[OK] SageMaker endpoint naming mode: {context.endpoint_naming_mode}")


def _aws_json(context, *arguments):
    command = [
        "aws",
        "--profile",
        context.runtime_profile,
        "--region",
        context.region,
        *arguments,
        "--output",
        "json",
    ]
    result = subprocess.run(
        command, check=True, capture_output=True, text=True, timeout=30
    )
    return json.loads(result.stdout)


def preflight_runtime_aws(environment, cell, model_names=None, model_environment=None):
    """Validate the runtime account and required SageMaker endpoints."""
    context = resolve_runtime_aws_context(environment, cell)
    identity = _aws_json(context, "sts", "get-caller-identity")
    actual_account_id = identity.get("Account")
    if actual_account_id != context.expected_runtime_account_id:
        raise RuntimeError(
            f"AWS profile '{context.runtime_profile}' resolves to account "
            f"'{actual_account_id}', expected '{context.expected_runtime_account_id}' "
            f"for {environment}/{cell}"
        )

    endpoints = []
    for model_name in model_names or []:
        endpoint_name = build_sagemaker_endpoint_name(
            model_environment or environment,
            cell,
            model_name,
        )
        endpoint = _aws_json(
            context,
            "sagemaker",
            "describe-endpoint",
            "--endpoint-name",
            endpoint_name,
        )
        status = endpoint.get("EndpointStatus")
        if status != "InService":
            raise RuntimeError(
                f"SageMaker endpoint '{endpoint_name}' is '{status}', expected 'InService'"
            )
        endpoints.append(endpoint_name)

    return context, endpoints


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=(
            "resolve",
            "runtime-profile",
            "ecr-profile",
            "endpoint-name",
            "preflight",
        ),
    )
    parser.add_argument("--environment", required=True)
    parser.add_argument("--cell", required=True)
    parser.add_argument("--model-name", action="append", default=[])
    parser.add_argument("--model-environment")
    return parser.parse_args()


def main():
    args = parse_args()
    context = resolve_runtime_aws_context(args.environment, args.cell)

    if args.command == "resolve":
        print(json.dumps(asdict(context), sort_keys=True))
    elif args.command == "runtime-profile":
        print(context.runtime_profile)
    elif args.command == "ecr-profile":
        print(context.ecr_profile)
    elif args.command == "endpoint-name":
        if len(args.model_name) != 1:
            raise ValueError("endpoint-name requires exactly one --model-name")
        print(
            build_sagemaker_endpoint_name(
                args.model_environment or args.environment,
                args.cell,
                args.model_name[0],
            )
        )
    else:
        checked_context, endpoints = preflight_runtime_aws(
            args.environment,
            args.cell,
            args.model_name,
            args.model_environment,
        )
        print(
            f"[OK] AWS runtime profile '{checked_context.runtime_profile}' uses "
            f"account '{checked_context.expected_runtime_account_id}'"
        )
        for endpoint in endpoints:
            print(f"[OK] SageMaker endpoint '{endpoint}' is InService")


if __name__ == "__main__":
    main()
