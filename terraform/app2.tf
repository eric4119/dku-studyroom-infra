resource "cloudstack_instance" "app2" {
  name             = "dku-studyroom-app2"
  display_name     = "dku-studyroom-app2"
  zone             = data.cloudstack_zone.dku.name
  template         = data.cloudstack_template.ubuntu.id
  service_offering = data.cloudstack_service_offering.small.id
  network_id       = var.shared_network_id
  root_disk_size   = 20

  user_data = "#cloud-config\n${yamlencode({
    ssh_authorized_keys = [trimspace(file(pathexpand("~/.ssh/dku-studyroom.pub")))]
  })}"
}
