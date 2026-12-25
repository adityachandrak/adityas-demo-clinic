variable "project" {
  type    = string
  default = "adityas-demo-clinic"
}

variable "aws_region" {
  type    = string
  default = "ap-south-1"
}

variable "alert_email" {
  description = "Receives alarm emails. AWS sends a confirmation link first."
  type        = string

  validation {
    condition     = can(regex("^[^@ ]+@[^@ ]+\\.[^@ ]+$", var.alert_email))
    error_message = "alert_email must be an email address."
  }
}

variable "api_reserved_concurrency" {
  description = "Ceiling on parallel API runs, to cap cost. -1 means no ceiling of its own; accounts with a total limit of 10 must keep -1."
  type        = number
  default     = -1
}

variable "daily_email" {
  description = "Send the morning summary to alert_email. Set false in terraform.tfvars to stop it."
  type        = bool
  default     = true
}
