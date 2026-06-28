# Bootstrap uses LOCAL state: it creates the GCS bucket that the main stack
# (infra/terraform) then uses as its remote backend. Run this once, first.
terraform {
  required_version = ">= 1.10"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
    time = {
      source  = "hashicorp/time"
      version = "~> 0.12"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
  # Auth via Application Default Credentials (ADC) — no key files.
}
