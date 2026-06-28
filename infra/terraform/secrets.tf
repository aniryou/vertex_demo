# Secret Manager — container only. The VALUE (real Snowflake account/PAT/etc.) is injected
# out-of-band (never in Terraform state). The snowflake stub reads it at runtime.

resource "google_secret_manager_secret" "snowflake_config" {
  secret_id = "snowflake-config"
  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_iam_member" "snowflake_config_accessor" {
  secret_id = google_secret_manager_secret.snowflake_config.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:vd-stub-snowflake@${var.project_id}.iam.gserviceaccount.com"
}
