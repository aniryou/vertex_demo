variable "project_id" {
  type        = string
  description = "GCP project for the vertex-demo sandbox."
}

variable "region" {
  type        = string
  description = "Primary region (verify Agent Engine / Model Armor / RAG Engine / Apigee availability)."
  default     = "us-central1"
}
