variable "subscription_id" {
  description = "Azure subscription ID (az account show --query id -o tsv)"
  type        = string
}

variable "prefix" {
  description = "Bruges i navnet på alle ressourcer"
  type        = string
  default     = "patrulje"
}

variable "location" {
  description = "Azure-region. North Europe er tæt på og billig."
  type        = string
  default     = "northeurope"
}

variable "dns_label" {
  description = "Giver <label>.<region>.cloudapp.azure.com. Skal være unikt i regionen."
  type        = string
}

variable "vm_size" {
  description = "B1ms (1 vCPU, 2 GB RAM) er nok til broker, ingest, dashboard og monitoring"
  type        = string
  default     = "Standard_B1ms"
}

variable "admin_username" {
  type    = string
  default = "azureuser"
}

variable "ssh_public_key_path" {
  type    = string
  default = "~/.ssh/id_ed25519.pub"
}

variable "admin_cidrs" {
  description = "IP'er der må SSH'e ind, fx [\"85.191.12.34/32\"]. Find din med: curl ifconfig.me"
  type        = list(string)
}

variable "repo_url" {
  description = "HTTPS-URL til gruppens GitHub-repo (det med robotkoden og mappen cloud/)"
  type        = string
}

variable "repo_subdir" {
  description = "Mappen i repoet hvor cloud-koden ligger"
  type        = string
  default     = "cloud"
}

variable "repo_branch" {
  type    = string
  default = "main"
}

variable "acme_email" {
  description = "E-mail til Let's Encrypt (advarsler om udløb)"
  type        = string
}

variable "auto_shutdown" {
  description = "Sluk VM'en kl. 23 hver aften. Lad den være false når robotten patruljerer om natten."
  type        = bool
  default     = false
}
