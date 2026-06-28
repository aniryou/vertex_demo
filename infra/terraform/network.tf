# VPC + subnets + the two PSC paths into Apigee/Agent-Engine.
#
#  - vd-subnet     hosts the PSC *consumer endpoint* (10.10.0.2) that reaches the PSC-only Apigee
#                  eval runtime, and the in-VPC Cloud Run tester (Direct VPC egress).
#  - vd-ae-subnet  backs the network attachment the deployed Agent Engine attaches to (PSC interface),
#                  so the engine can egress to 10.10.0.2.

resource "google_compute_network" "vd_net" {
  name                    = "vd-net"
  auto_create_subnetworks = false
  routing_mode            = "REGIONAL"
}

resource "google_compute_subnetwork" "vd_subnet" {
  name                     = "vd-subnet"
  ip_cidr_range            = "10.10.0.0/24"
  region                   = var.region
  network                  = google_compute_network.vd_net.id
  private_ip_google_access = true
}

resource "google_compute_subnetwork" "vd_ae_subnet" {
  name                     = "vd-ae-subnet"
  ip_cidr_range            = "10.10.1.0/28"
  region                   = var.region
  network                  = google_compute_network.vd_net.id
  private_ip_google_access = false
}

# Reserved internal IP for the Apigee PSC consumer endpoint.
resource "google_compute_address" "vd_apigee_psc_ip" {
  name         = "vd-apigee-psc-ip"
  address_type = "INTERNAL"
  address      = "10.10.0.2"
  purpose      = "GCE_ENDPOINT"
  subnetwork   = google_compute_subnetwork.vd_subnet.id
  region       = var.region
}

# PSC consumer endpoint → Apigee instance service attachment (empty LB scheme = PSC).
resource "google_compute_forwarding_rule" "vd_apigee_psc" {
  name                  = "vd-apigee-psc"
  region                = var.region
  network               = google_compute_network.vd_net.id
  ip_address            = google_compute_address.vd_apigee_psc_ip.id
  target                = var.apigee_service_attachment
  load_balancing_scheme = ""
}

# Network attachment the Agent Engine PSC interface connects to (ACCEPT_AUTOMATIC).
resource "google_compute_network_attachment" "vd_ae_psc_na" {
  name                  = "vd-ae-psc-na"
  region                = var.region
  connection_preference = "ACCEPT_AUTOMATIC"
  subnetworks           = [google_compute_subnetwork.vd_ae_subnet.id]
}
