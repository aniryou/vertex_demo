# IAM that was applied out-of-band while bringing the stack up. Non-authoritative
# (`_iam_member`) bindings — each manages exactly one (resource, role, member) tuple.

# --- Custom role: lets the Vertex AI service agent provision the Agent Engine PSC interface ---
resource "google_project_iam_custom_role" "vd_agent_engine_psc_i" {
  role_id     = "vdAgentEnginePscI"
  title       = "VD Agent Engine PSC-I"
  description = "Lets the Vertex AI service agent provision a PSC interface against a network attachment"
  stage       = "GA"
  permissions = [
    "compute.networkAttachments.get",
    "compute.networkAttachments.list",
    "compute.networkAttachments.update",
    "compute.networkAttachments.use",
  ]
}

# --- Vertex AI service agent: networking perms for PSC-I (networkUser + the custom role; networkAdmin as a superset belt-and-suspenders) ---
resource "google_project_iam_member" "aiplatform_network_user" {
  project = var.project_id
  role    = "roles/compute.networkUser"
  member  = "serviceAccount:${local.aiplatform_agent}"
}

resource "google_project_iam_member" "aiplatform_network_admin" {
  project = var.project_id
  role    = "roles/compute.networkAdmin"
  member  = "serviceAccount:${local.aiplatform_agent}"
}

resource "google_project_iam_member" "aiplatform_psc_i_custom" {
  project = var.project_id
  role    = google_project_iam_custom_role.vd_agent_engine_psc_i.id
  member  = "serviceAccount:${local.aiplatform_agent}"
}

# --- Apigee service agent: mint <GoogleIDToken>s as the proxy deployment SA (gateway identity) ---
resource "google_service_account_iam_member" "apigee_agent_actas_proxy_sa" {
  service_account_id = "projects/${var.project_id}/serviceAccounts/${local.proxy_sa}"
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = "serviceAccount:${local.apigee_agent}"
}

# --- Proxy SA can invoke the IAM-gated Cloud Run backends + the in-VPC tester ---
resource "google_cloud_run_v2_service_iam_member" "proxy_invoker" {
  for_each = toset(["vd-sap", "vd-orders", "vd-snowflake", "vd-apigee-tester"])
  project  = var.project_id
  location = var.region
  name     = each.value
  role     = "roles/run.invoker"
  member   = "serviceAccount:${local.proxy_sa}"
}
