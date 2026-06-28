output "network_self_link" {
  description = "vd-net VPC self-link."
  value       = google_compute_network.vd_net.self_link
}

output "apigee_psc_endpoint_ip" {
  description = "Private IP of the Apigee PSC consumer endpoint (reach the eval runtime here)."
  value       = google_compute_address.vd_apigee_psc_ip.address
}

output "agent_engine_network_attachment" {
  description = "Network attachment the Agent Engine PSC interface attaches to (psc_interface_config.network_attachment)."
  value       = google_compute_network_attachment.vd_ae_psc_na.id
}
