#!/usr/bin/env bash
# Build one image and deploy the three stub services to Cloud Run.
# M3 posture: IAM-gated (--no-allow-unauthenticated), each as its own service account.
# M4 will tighten ingress to internal + PSC behind Apigee (and flip snowflake to app-enforced).
set -euo pipefail

PROJECT="${GCP_PROJECT_ID:?set GCP_PROJECT_ID}"
REGION="${GCP_REGION:-us-central1}"
IMAGE="${REGION}-docker.pkg.dev/${PROJECT}/vertex-demo/stubs:latest"

cd "$(dirname "$0")"
echo "Building $IMAGE ..."
gcloud builds submit --tag "$IMAGE" --project "$PROJECT" .

deploy() { # name  service-account  app_module  auth_flag
  gcloud run deploy "$1" \
    --image "$IMAGE" --region "$REGION" --project "$PROJECT" \
    --service-account "$2" \
    --set-env-vars "APP_MODULE=$3" \
    --ingress all --quiet "$4"
}

# SAP / orders: IAM-gated (called on the gateway identity).
deploy vd-sap         "vd-stub-sap@${PROJECT}.iam.gserviceaccount.com"        "sap_stub.app:app"             "--no-allow-unauthenticated"
deploy vd-orders      "vd-stub-orders@${PROJECT}.iam.gserviceaccount.com"     "order_actions_stub.app:app"   "--no-allow-unauthenticated"
# Snowflake: public, **app-enforced OBO bearer** (no Cloud Run invoker check) — M4 fronts it with Apigee + internal ingress/PSC.
deploy vd-snowflake   "vd-stub-snowflake@${PROJECT}.iam.gserviceaccount.com"  "snowflake_stub.app:app"       "--no-invoker-iam-check"

echo "Deployed: vd-sap, vd-orders, vd-snowflake"
