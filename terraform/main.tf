data "cloudstack_template" "ubuntu" {
  template_filter = "featured"
  filter {
    name  = "name"
    value = "^Ubuntu_24[.]04$"
  }
}

data "cloudstack_service_offering" "small" {
  filter {
    name  = "name"
    value = "^Small$"
  }
}

resource "cloudstack_instance" "web_test" {
  name             = "studyroom-web-ssh"
  display_name     = "studyroom-web-ssh"
  zone             = data.cloudstack_zone.dku.name
  template         = data.cloudstack_template.ubuntu.id
  service_offering = data.cloudstack_service_offering.small.id
  network_id       = var.shared_network_id
  root_disk_size   = 20
  user_data = "#cloud-config\n${yamlencode({
    ssh_authorized_keys = [trimspace(file(pathexpand("~/.ssh/dku-studyroom.pub")))]
  })}"
}
