#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ "${1:-}" = "--help" ] || [ "${1:-}" = "-h" ]; then
  echo "Usage: bash $0 [first-time-runner-registration-token]"
  echo "Configure ${SCRIPT_DIR}/.env first (see .env.example). Starts cron + runner by default."
  exit 0
fi
if [ "$#" -gt 1 ]; then
  echo "Expected at most one runner registration token argument." >&2
  exit 1
fi

# The local .env uses shell assignment syntax; load only a trusted local file.
ENV_FILE="${RUNNER_ENV_FILE:-${SCRIPT_DIR}/.env}"
if [ -f "${ENV_FILE}" ]; then
  set -a
  source "${ENV_FILE}"
  set +a
fi

RUNNER_NAME="${RUNNER_NAME:-oilprice-github-runner}"
IMAGE_NAME="${IMAGE_NAME:-oilprice-github-runner:latest}"
DATA_DIR="${DATA_DIR:-${RUNNER_DATA_DIR:-/docker/oilprice/github-runner}}"
GITHUB_REPOSITORY="${GITHUB_REPOSITORY:-luckkyboy/chinese-oil-price-data}"
GH_REPOSITORY_URL="${GH_REPOSITORY_URL:-https://github.com/${GITHUB_REPOSITORY}}"
GH_RUNNER_TOKEN="${1:-${GH_RUNNER_TOKEN:-}}"
GH_RUNNER_LABELS="${GH_RUNNER_LABELS:-oilprice}"
RUNNER_VERSION="${RUNNER_VERSION:-2.334.0}"
ENABLE_WORKFLOW_CRON="${ENABLE_WORKFLOW_CRON:-true}"
GITHUB_TOKEN="${GITHUB_TOKEN:-}"
GITHUB_REF="${GITHUB_REF:-main}"
STARTUP_TIMEOUT="${STARTUP_TIMEOUT:-300}"
if [[ ! "$STARTUP_TIMEOUT" =~ ^[1-9][0-9]*$ ]]; then
  echo "STARTUP_TIMEOUT must be a positive number of seconds." >&2
  exit 1
fi

if [ "${ENABLE_WORKFLOW_CRON}" != "true" ] && [ "${ENABLE_WORKFLOW_CRON}" != "false" ]; then
  echo "ENABLE_WORKFLOW_CRON must be true or false." >&2
  exit 1
fi
if [ "${ENABLE_WORKFLOW_CRON}" = "true" ]; then
  if [ -z "${GITHUB_TOKEN}" ] || [ "${GITHUB_TOKEN}" = "replace-with-fine-grained-personal-access-token" ]; then
    echo "Set GITHUB_TOKEN in ${ENV_FILE} (repository Actions: Read and write permission)." >&2
    exit 1
  fi
  if [[ ! "${GITHUB_REPOSITORY}" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]; then
    echo "GITHUB_REPOSITORY must be owner/repository." >&2
    exit 1
  fi
fi
if [ -z "${GH_RUNNER_TOKEN}" ] && [ ! -f "${DATA_DIR}/actions-runner/.runner" ]; then
  echo "First registration requires GH_RUNNER_TOKEN in ${ENV_FILE} or as the first argument." >&2
  echo "An existing ${DATA_DIR}/actions-runner/.runner can be reused without a registration token." >&2
  exit 1
fi

mkdir -p "${DATA_DIR}"

docker build -t "${IMAGE_NAME}" "${SCRIPT_DIR}"

BACKUP_NAME="${RUNNER_NAME}-rollback-$(date +%s)-$$"
old_saved=false
new_attempted=false
committed=false
rollback() {
  status=$?
  trap - EXIT
  if [ "$committed" = false ]; then
    if [ "$new_attempted" = true ]; then
      # Never restart the old runner while the new one may still use its data.
      if ! remaining=$(docker ps -a --filter "name=^/${RUNNER_NAME}$" --format '{{.Names}}'); then
        echo "Cannot inspect replacement; rollback stopped to avoid two runners." >&2
        exit 1
      fi
      if [ -n "$remaining" ] && ! docker rm -f "${RUNNER_NAME}"; then
        echo "Cannot remove new container; old container retained as ${BACKUP_NAME}." >&2
        exit 1
      fi
    fi
    if [ "$old_saved" = true ]; then
      docker rename "${BACKUP_NAME}" "${RUNNER_NAME}" && docker start "${RUNNER_NAME}" || {
        echo "Rollback failed; inspect retained container ${BACKUP_NAME}." >&2
        exit 1
      }
      echo "Restored previous container." >&2
    fi
  fi
  exit "$status"
}
trap rollback EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
# Preserve the old container and its image until the replacement is ready.
if docker inspect --type container "${RUNNER_NAME}" >/dev/null 2>&1; then
  docker rename "${RUNNER_NAME}" "${BACKUP_NAME}"
  old_saved=true
  docker stop --time 30 "${BACKUP_NAME}"
fi
export GH_RUNNER_TOKEN GITHUB_TOKEN
new_attempted=true
docker run -d --restart unless-stopped --name "${RUNNER_NAME}" \
  --log-driver json-file \
  --log-opt max-size=10m \
  --log-opt max-file=3 \
  -v "${DATA_DIR}:/runner-data" \
  --shm-size 500m \
  --add-host host.docker.internal:host-gateway \
  -e GH_REPOSITORY_URL="${GH_REPOSITORY_URL}" \
  -e GH_RUNNER_TOKEN \
  -e GH_RUNNER_NAME="${RUNNER_NAME}" \
  -e GH_RUNNER_LABELS="${GH_RUNNER_LABELS}" \
  -e RUNNER_VERSION="${RUNNER_VERSION}" \
  -e TZ=Asia/Shanghai \
  -e ENABLE_WORKFLOW_CRON="${ENABLE_WORKFLOW_CRON}" \
  -e GITHUB_REPOSITORY="${GITHUB_REPOSITORY}" \
  -e GITHUB_TOKEN \
  -e GITHUB_REF="${GITHUB_REF}" \
  -e GITHUB_WORKFLOW=daily-fetch.yml \
  -e DISABLE_MODEL_SOURCE_CHECK=True \
  "${IMAGE_NAME}"

deadline=$((SECONDS + STARTUP_TIMEOUT))
ready=false
while [ "$SECONDS" -lt "$deadline" ]; do
  state=$(docker inspect --format '{{.State.Status}} {{.RestartCount}}' "${RUNNER_NAME}")
  if [ "$state" != "running 0" ]; then
    echo "New container exited or restarted: ${state}" >&2
    break
  fi
  if docker exec "${RUNNER_NAME}" python3 /opt/oilprice-cron/check-ready.py \
      && docker logs "${RUNNER_NAME}" 2>&1 | grep 'Listening for Jobs' >/dev/null; then
    ready=true
    break
  fi
  sleep 2
done
if [ "$ready" != true ]; then
  echo "Runner did not become ready within ${STARTUP_TIMEOUT}s; rolling back." >&2
  exit 1
fi
committed=true
if [ "$old_saved" = true ]; then
  docker rm "${BACKUP_NAME}"
fi
echo "Started ${RUNNER_NAME}"
echo "Workflow cron: ${ENABLE_WORKFLOW_CRON}; timezone: Asia/Shanghai"
echo "Logs: docker logs -f ${RUNNER_NAME}"
