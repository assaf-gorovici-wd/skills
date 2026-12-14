#!/usr/bin/env bash
# Run parse_local_pdf.py inside the candidate-parsing ECR image.
# Prerequisites: Docker running, `aws ecr get-login-password` working, ~/.aws for LLM/SageMaker.
#
# Usage:
#   ./run_parse_local_pdf_docker.sh /path/to/resume.pdf /path/to/output.json
# Defaults (second line) use monorepo paths:
#   ./run_parse_local_pdf_docker.sh \
#     "${HOME}/hiredscore/git/candidate_parsing/English CV.pdf" \
#     "${HOME}/hs_debug_logs/english_cv_samurai.json"

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PARSE_SCRIPT="${PARSE_SCRIPT:-${SCRIPT_DIR}/parse_local_pdf.py}"
IMAGE="749425658711.dkr.ecr.us-east-1.amazonaws.com/candidate-parsing:master"
AWS_PROFILE="${AWS_PROFILE:-production}"
HIREDSCORE_ENVIRONMENT="${HIREDSCORE_ENVIRONMENT:-production}"
HIREDSCORE_CELL="${HIREDSCORE_CELL:-0000}"

aws sts get-caller-identity --profile "${AWS_PROFILE}" >/dev/null

if ! docker image inspect "${IMAGE}" &>/dev/null; then
  echo "Image not found locally; logging in to ECR and pulling ${IMAGE} ..."
  aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin 749425658711.dkr.ecr.us-east-1.amazonaws.com
  docker pull --platform linux/amd64 "${IMAGE}"
fi

PDF_HOST_PATH="${1:-${HOME}/hiredscore/git/candidate_parsing/English CV.pdf}"
OUT_HOST_PATH="${2:-${HOME}/hs_debug_logs/english_cv_samurai.json}"

PDF_DIR="$(cd "$(dirname "${PDF_HOST_PATH}")" && pwd)"
PDF_BASE="$(basename "${PDF_HOST_PATH}")"
OUT_DIR="$(dirname "${OUT_HOST_PATH}")"
OUT_BASE="$(basename "${OUT_HOST_PATH}")"
mkdir -p "${OUT_DIR}"

USER_NO_DOTS="${USER//./}"

docker run --rm --platform linux/amd64 \
  --entrypoint /bin/bash \
  -e "USER=${USER_NO_DOTS}" \
  -e PYTHONPATH=/opt/HSConfiguration \
  -e MODEL_MANAGER_PATH=/tmp/model_manager \
  -e AWS_DEFAULT_REGION=us-east-1 \
  -e "AWS_PROFILE=${AWS_PROFILE}" \
  -e AWS_SDK_LOAD_CONFIG=true \
  -e USE_IRSA_FOR_AWS_S3_ACCESS=true \
  -e "HIREDSCORE_ENVIRONMENT=${HIREDSCORE_ENVIRONMENT}" \
  -e "HIREDSCORE_CELL=${HIREDSCORE_CELL}" \
  -v "${HOME}/.aws:/home/app/.aws:ro" \
  -v "${PARSE_SCRIPT}:/home/app/parse_local_pdf.py:ro" \
  -v "${OUT_DIR}:/tmp/parse_out" \
  -v "${HOME}/hiredscore/git/HSAccountSettings:/opt/HSAccountSettings:ro" \
  -v "${HOME}/hiredscore/git/HSConfiguration:/opt/HSConfiguration:ro" \
  -v "${PDF_DIR}:/data:ro" \
  "${IMAGE}" \
  -c 'mkdir -p /tmp/model_manager && exec python /home/app/parse_local_pdf.py \
    --pdf-path "/data/$1" \
    --output "/tmp/parse_out/$2"' \
  -- "${PDF_BASE}" "${OUT_BASE}"

echo "Output should be at: ${OUT_HOST_PATH}"
