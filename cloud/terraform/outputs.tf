output "public_ip" {
  value = azurerm_public_ip.pip.ip_address
}

output "fqdn" {
  value = azurerm_public_ip.pip.fqdn
}

output "dashboard_url" {
  value = "https://${azurerm_public_ip.pip.fqdn}"
}

output "mqtt_endpoint" {
  value = "${azurerm_public_ip.pip.fqdn}:8883 (TLS)"
}

output "ssh" {
  value = "ssh ${var.admin_username}@${azurerm_public_ip.pip.ip_address}"
}
