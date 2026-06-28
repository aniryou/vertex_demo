locals {
  # APIs the stack needs. (bigquery / cloudtrace / monitoring / logging / storage
  # are already enabled on this project; listed here to keep enablement declarative.)
  apis = [
    "cloudresourcemanager.googleapis.com",
    "serviceusage.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "sts.googleapis.com",
    "aiplatform.googleapis.com",  # Vertex AI: Agent Engine, RAG Engine, Gemini
    "vectorsearch.googleapis.com", # backs RAG Engine in Serverless mode
    "run.googleapis.com",          # Cloud Run: tool stubs
    "artifactregistry.googleapis.com",
    "secretmanager.googleapis.com",
    "cloudbuild.googleapis.com",
    "cloudtrace.googleapis.com",
    "monitoring.googleapis.com",
    "logging.googleapis.com",
    "modelarmor.googleapis.com", # prompt-injection screen on the model path
    "apigee.googleapis.com",     # API is free; the Apigee ORG is the billable part (we use a 60-day EVAL org, $0)
  ]

  # One service account per workload (identity boundary). Apigee + CI added with their phases.
  service_accounts = {
    agent          = "agent runtime (Agent Engine)"
    stub_snowflake = "snowflake/data Cloud Run stub"
    stub_sap       = "SAP credit Cloud Run stub"
    stub_orders    = "order-actions Cloud Run stub"
    apigee_proxy   = "Apigee egress proxy (mints GoogleIDToken; gets run.invoker later)"
  }
}

resource "google_project_service" "enabled" {
  for_each           = toset(local.apis)
  service            = each.value
  disable_on_destroy = false
}

# Let API enablement propagate before creating API-backed resources.
resource "time_sleep" "api_propagation" {
  depends_on      = [google_project_service.enabled]
  create_duration = "30s"
}

# --- Terraform remote-state backend bucket (this bootstrap itself uses local state) ---
resource "google_storage_bucket" "tfstate" {
  name                        = "${var.project_id}-vertex-demo-tfstate"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = false
  versioning { enabled = true }
}

# --- KB docs: source for the Vertex AI RAG Engine corpus (M1) ---
resource "google_storage_bucket" "kb" {
  name                        = "${var.project_id}-vertex-demo-kb"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = true
}

# --- Build artifacts: OpenAPI specs, etc. ---
resource "google_storage_bucket" "artifacts" {
  name                        = "${var.project_id}-vertex-demo-artifacts"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = true
}

# --- Container images (agent + stubs) ---
resource "google_artifact_registry_repository" "images" {
  repository_id = "vertex-demo"
  location      = var.region
  format        = "DOCKER"
  description   = "vertex-demo agent + stub images"
  depends_on    = [time_sleep.api_propagation]
}

# --- Per-workload service accounts ---
resource "google_service_account" "sa" {
  for_each     = local.service_accounts
  account_id   = "vd-${replace(each.key, "_", "-")}"
  display_name = "vertex-demo: ${each.value}"
  depends_on   = [time_sleep.api_propagation]
}
