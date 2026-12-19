#!/usr/bin/env bash
set -euo pipefail

# CodeFlight / BugForge Enterprise — Google Cloud Run Deployment Script (Bash / Cloud Shell / macOS / Linux)
#
# Usage (Unified single-service mode — recommended for immediate deploy):
#   PROJECT_ID="your-gcp-project" REGION="us-central1" BOOTSTRAP=true ./deploy/cloudrun-deploy.sh
#
# Usage (Durable GCP Firestore + GCS persistence):
#   PROJECT_ID="your-gcp-project" PERSISTENCE_BACKEND=gcp MAX_INSTANCES=5 ./deploy/cloudrun-deploy.sh
#
# Usage (Split 2-service backend + nginx frontend mode):
#   PROJECT_ID="your-gcp-project" DEPLOY_MODE=split ./deploy/cloudrun-deploy.sh

: "${PROJECT_ID:?Set PROJECT_ID (GCP project ID)}"
REGION="${REGION:-us-central1}"
DEPLOY_MODE="${DEPLOY_MODE:-unified}"            # unified | split
PERSISTENCE_BACKEND="${PERSISTENCE_BACKEND:-local}"  # local | gcp
REPO="${ARTIFACT_REPO:-codeflight}"
SERVICE_NAME="${SERVICE_NAME:-codeflight}"
GCS_BUCKET="${GCS_ARTIFACTS_BUCKET:-codeflight-artifacts-${PROJECT_ID}}"
GEMINI_SECRET="${GEMINI_SECRET_NAME:-bugforge-gemini-api-key}"
ANTIGRAVITY_SECRET="${ANTIGRAVITY_SECRET_NAME:-bugforge-antigravity-key}"
ADK_MODEL="${ADK_DEFAULT_MODEL:-gemini-2.5-flash}"
MIN_INSTANCES="${MIN_INSTANCES:-1}"
MAX_INSTANCES="${MAX_INSTANCES:-1}"
CPU="${CPU:-2}"
MEMORY="${MEMORY:-4Gi}"
BOOTSTRAP="${BOOTSTRAP:-false}"
ALLOW_NO_GEMINI_KEY="${ALLOW_NO_GEMINI_KEY:-false}"
TAG="$(date -u +%Y%m%d-%H%M%S)"

if [ "${PERSISTENCE_BACKEND}" = "local" ] && [ "${MAX_INSTANCES}" -gt 1 ]; then
  echo "WARN: PERSISTENCE_BACKEND=local uses container-local SQLite/workspaces; clamping MAX_INSTANCES=1."
  MAX_INSTANCES=1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}/.."

if [ "${BOOTSTRAP}" = "true" ]; then
  echo "==> [Bootstrap] Enabling required GCP APIs..."
  APIS="run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com"
  if [ "${PERSISTENCE_BACKEND}" = "gcp" ]; then
    APIS="${APIS} firestore.googleapis.com storage.googleapis.com"
  fi
  gcloud services enable ${APIS} --project "${PROJECT_ID}"

  echo "==> [Bootstrap] Ensuring Artifact Registry repo '${REPO}' exists..."
  if ! gcloud artifacts repositories describe "${REPO}" --location "${REGION}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
    gcloud artifacts repositories create "${REPO}" \
      --repository-format=docker \
      --location="${REGION}" \
      --description="CodeFlight / BugForge Enterprise container images" \
      --project="${PROJECT_ID}"
  fi

  PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)')"
  RUNTIME_SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"
  echo "==> [Bootstrap] Granting IAM roles to ${RUNTIME_SA}..."
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${RUNTIME_SA}" \
    --role="roles/secretmanager.secretAccessor" \
    --quiet

  if [ "${PERSISTENCE_BACKEND}" = "gcp" ]; then
    gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
      --member="serviceAccount:${RUNTIME_SA}" \
      --role="roles/datastore.user" \
      --quiet
    gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
      --member="serviceAccount:${RUNTIME_SA}" \
      --role="roles/storage.objectAdmin" \
      --quiet
    if ! gcloud storage buckets describe "gs://${GCS_BUCKET}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
      gcloud storage buckets create "gs://${GCS_BUCKET}" \
        --location="${REGION}" \
        --uniform-bucket-level-access \
        --project="${PROJECT_ID}"
    fi
  fi
fi

SECRETS_LIST=()
if gcloud secrets describe "${GEMINI_SECRET}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
  SECRETS_LIST+=("GEMINI_API_KEY=${GEMINI_SECRET}:latest")
elif [ "${ALLOW_NO_GEMINI_KEY}" != "true" ]; then
  echo "ERROR: Secret '${GEMINI_SECRET}' not found in project '${PROJECT_ID}'."
  echo "Create it first:"
  echo "  printf '%s' 'YOUR_GEMINI_API_KEY' | gcloud secrets create ${GEMINI_SECRET} --data-file=- --project=${PROJECT_ID}"
  echo "Or set ALLOW_NO_GEMINI_KEY=true for offline fallback mode."
  exit 1
fi

if gcloud secrets describe "${ANTIGRAVITY_SECRET}" --project "${PROJECT_ID}" >/dev/null 2>&1; then
  SECRETS_LIST+=("ANTIGRAVITY_API_KEY=${ANTIGRAVITY_SECRET}:latest")
fi

ENV_VARS="ENVIRONMENT=production,PERSISTENCE_BACKEND=${PERSISTENCE_BACKEND},SQLITE_DB_PATH=/var/bugforge/control/bugforge.db,PLANE_A_ROOT=/var/bugforge/control,PLANE_B_ROOT=/var/bugforge/workspaces,TEMPLATES_ROOT=/app/templates,ADK_DEFAULT_MODEL=${ADK_MODEL}"
if [ "${PERSISTENCE_BACKEND}" = "gcp" ]; then
  ENV_VARS="${ENV_VARS},GCP_PROJECT_ID=${PROJECT_ID},GCS_ARTIFACTS_BUCKET=${GCS_BUCKET}"
fi

SECRET_ARGS=()
if [ "${#SECRETS_LIST[@]}" -gt 0 ]; then
  JOINED_SECRETS="$(IFS=,; echo "${SECRETS_LIST[*]}")"
  SECRET_ARGS=(--set-secrets "${JOINED_SECRETS}")
fi

if [ "${DEPLOY_MODE}" = "unified" ]; then
  APP_IMG="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO}/${SERVICE_NAME}:${TAG}"
  ENV_VARS="${ENV_VARS},FRONTEND_DIST_DIR=/app/frontend_dist"

  echo "==> Building & pushing unified image via Cloud Build: ${APP_IMG}"
  gcloud builds submit \
    --project "${PROJECT_ID}" \
    --region "${REGION}" \
    --config deploy/cloudbuild.yaml \
    --substitutions "_IMAGE=${APP_IMG}" \
    .

  echo "==> Deploying unified Cloud Run service '${SERVICE_NAME}'..."
  gcloud run deploy "${SERVICE_NAME}" \
    --project "${PROJECT_ID}" \
    --region "${REGION}" \
    --image "${APP_IMG}" \
    --execution-environment gen2 \
    --port 8080 \
    --cpu "${CPU}" \
    --memory "${MEMORY}" \
    --timeout 3600 \
    --session-affinity \
    --no-cpu-throttling \
    --concurrency 20 \
    --min-instances "${MIN_INSTANCES}" \
    --max-instances "${MAX_INSTANCES}" \
    --set-env-vars "${ENV_VARS}" \
    "${SECRET_ARGS[@]}" \
    --allow-unauthenticated

  APP_URL="$(gcloud run services describe "${SERVICE_NAME}" --project "${PROJECT_ID}" --region "${REGION}" --format 'value(status.url)')"
  echo "==> Verifying /ready probe..."
  curl -fsS "${APP_URL}/ready" && echo ""
  echo "==> Deployment complete!"
  echo "    App URL           : ${APP_URL}"
  echo "    Organizer Console : ${APP_URL}/organizer"
  echo "    Candidate Portal  : ${APP_URL}/candidate"
else
  BACKEND_NAME="${SERVICE_NAME}-backend"
  FRONTEND_NAME="${SERVICE_NAME}-frontend"
  BACKEND_IMG="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO}/${BACKEND_NAME}:${TAG}"
  FRONTEND_IMG="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO}/${FRONTEND_NAME}:${TAG}"

  echo "==> Building & pushing backend image: ${BACKEND_IMG}"
  gcloud builds submit \
    --project "${PROJECT_ID}" \
    --region "${REGION}" \
    --config deploy/cloudbuild.backend.yaml \
    --substitutions "_IMAGE=${BACKEND_IMG}" \
    .

  echo "==> Deploying backend service '${BACKEND_NAME}'..."
  gcloud run deploy "${BACKEND_NAME}" \
    --project "${PROJECT_ID}" \
    --region "${REGION}" \
    --image "${BACKEND_IMG}" \
    --execution-environment gen2 \
    --port 8080 \
    --cpu "${CPU}" \
    --memory "${MEMORY}" \
    --timeout 3600 \
    --session-affinity \
    --no-cpu-throttling \
    --concurrency 20 \
    --min-instances "${MIN_INSTANCES}" \
    --max-instances "${MAX_INSTANCES}" \
    --set-env-vars "${ENV_VARS}" \
    "${SECRET_ARGS[@]}" \
    --allow-unauthenticated

  BACKEND_URL="$(gcloud run services describe "${BACKEND_NAME}" --project "${PROJECT_ID}" --region "${REGION}" --format 'value(status.url)')"

  echo "==> Building & pushing frontend image: ${FRONTEND_IMG}"
  gcloud builds submit \
    --project "${PROJECT_ID}" \
    --region "${REGION}" \
    --config deploy/cloudbuild.frontend.yaml \
    --substitutions "_IMAGE=${FRONTEND_IMG}" \
    .

  echo "==> Deploying frontend nginx proxy '${FRONTEND_NAME}'..."
  gcloud run deploy "${FRONTEND_NAME}" \
    --project "${PROJECT_ID}" \
    --region "${REGION}" \
    --image "${FRONTEND_IMG}" \
    --port 8080 \
    --cpu 1 \
    --memory 512Mi \
    --timeout 3600 \
    --session-affinity \
    --min-instances "${MIN_INSTANCES}" \
    --max-instances 10 \
    --set-env-vars "BACKEND_URL=${BACKEND_URL}" \
    --allow-unauthenticated

  FRONTEND_URL="$(gcloud run services describe "${FRONTEND_NAME}" --project "${PROJECT_ID}" --region "${REGION}" --format 'value(status.url)')"
  echo "==> Deployment complete (Split mode)!"
  echo "    Frontend: ${FRONTEND_URL}"
  echo "    Backend:  ${BACKEND_URL}"
fi
