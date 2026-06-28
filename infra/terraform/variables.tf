variable "project_id" {
  type        = string
  description = "GCP project for the vertex-demo sandbox."
}

variable "project_number" {
  type        = string
  description = "GCP project number (used to name Google-managed service agents)."
}

variable "region" {
  type        = string
  description = "Primary region."
  default     = "us-central1"
}

variable "apigee_service_attachment" {
  type        = string
  description = <<-EOT
    Self-link of the Apigee eval instance's PSC service attachment (in the Apigee tenant project).
    The PSC consumer endpoint forwarding rule targets this. From:
      gcloud compute forwarding-rules describe vd-apigee-psc --region=us-central1 --format='value(target)'
  EOT
}

locals {
  # Google-managed service agents.
  aiplatform_agent = "service-${var.project_number}@gcp-sa-aiplatform.iam.gserviceaccount.com"
  apigee_agent     = "service-${var.project_number}@gcp-sa-apigee.iam.gserviceaccount.com"
  # Per-workload SA created in infra/bootstrap.
  proxy_sa = "vd-apigee-proxy@${var.project_id}.iam.gserviceaccount.com"
}
