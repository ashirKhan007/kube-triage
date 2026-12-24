variable "name" {
  description = "Short name used in all resource names"
  type        = string
  default     = "kube-triage"
}

variable "location" {
  description = "Azure region"
  type        = string
  default     = "uaenorth"
}

variable "key_vault_name" {
  description = "Globally unique Key Vault name, 3 to 24 characters"
  type        = string
}

variable "node_size" {
  description = "VM size of the cluster nodes"
  type        = string
  default     = "Standard_B2s_v2"
}

variable "node_count" {
  description = "Number of cluster nodes"
  type        = number
  default     = 1
}
