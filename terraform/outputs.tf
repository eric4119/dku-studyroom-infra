output "instance_private_ips" {
  description = "Private IP addresses of the four service VMs"
  value = {
    app1          = cloudstack_instance.web_test.ip_address
    app2          = cloudstack_instance.app2.ip_address
    database      = cloudstack_instance.db.ip_address
    load_balancer = cloudstack_instance.lb.ip_address
  }
}
