output "tfstate_bucket" {
  description = "GCS bucket for the main stack's remote state backend."
  value       = google_storage_bucket.tfstate.name
}

output "kb_bucket" {
  value = google_storage_bucket.kb.name
}

output "artifacts_bucket" {
  value = google_storage_bucket.artifacts.name
}

output "artifact_registry" {
  value = google_artifact_registry_repository.images.id
}

output "service_accounts" {
  description = "Per-workload service account emails."
  value       = { for k, s in google_service_account.sa : k => s.email }
}
