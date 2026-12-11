resource "cloudstack_instance" "lb" {
  name             = "dku-studyroom-lb"
  display_name     = "dku-studyroom-lb"
  zone             = data.cloudstack_zone.dku.name
  template         = data.cloudstack_template.ubuntu.id
  service_offering = data.cloudstack_service_offering.small.id
  network_id       = var.shared_network_id
  root_disk_size   = 20

  user_data = "#cloud-config\n${yamlencode({
    ssh_authorized_keys = [trimspace(file(pathexpand("~/.ssh/dku-studyroom.pub")))]
  })}"
}
