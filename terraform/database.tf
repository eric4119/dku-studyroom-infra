data "cloudstack_service_offering" "medium" {
  filter {
    name  = "name"
    value = "^Medium$"
  }
}

resource "cloudstack_instance" "db" {
  name             = "dku-studyroom-db"
  display_name     = "dku-studyroom-db"
  zone             = data.cloudstack_zone.dku.name
  template         = data.cloudstack_template.ubuntu.id
  service_offering = data.cloudstack_service_offering.medium.id
  network_id       = var.shared_network_id
  root_disk_size   = 20

  user_data = "#cloud-config\n${yamlencode({
    ssh_authorized_keys = [trimspace(file(pathexpand("~/.ssh/dku-studyroom.pub")))]
  })}"
}
