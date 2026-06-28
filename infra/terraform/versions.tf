# Main stack — remote state in the GCS bucket that infra/bootstrap created.
terraform {
  required_version = ">= 1.10"

  # Partial backend config — pass bucket/prefix at init (e.g. from $TF_STATE_BUCKET):
  #   terraform init -backend-config="bucket=..." -backend-config="prefix=..."
  backend "gcs" {}

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
  # Auth via Application Default Credentials (ADC) — no key files.
}
