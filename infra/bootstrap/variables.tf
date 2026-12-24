variable "project" {
  description = "Short name used as a prefix for every resource."
  type        = string
  default     = "adityas-demo-clinic"
}

variable "aws_region" {
  description = "Home region. Mumbai is closest to the clinic's visitors."
  type        = string
  default     = "ap-south-1"
}

variable "github_owner" {
  type    = string
  default = "adityachandrak"
}

variable "github_repo" {
  type    = string
  default = "adityas-demo-clinic"
}

variable "github_owner_id" {
  description = "Numeric GitHub account ID. See docs/SETUP.md, step 3."
  type        = string

  validation {
    condition     = can(regex("^[0-9]+$", var.github_owner_id))
    error_message = "github_owner_id must contain digits only."
  }
}

variable "github_repo_id" {
  description = "Numeric GitHub repository ID. See docs/SETUP.md, step 3."
  type        = string

  validation {
    condition     = can(regex("^[0-9]+$", var.github_repo_id))
    error_message = "github_repo_id must contain digits only."
  }
}

variable "create_github_oidc_provider" {
  description = "An AWS account can hold only one GitHub OIDC provider. Set to false if an older project already created it."
  type        = bool
  default     = true
}

variable "budget_email" {
  description = "Address that receives cost alerts."
  type        = string

  validation {
    condition     = can(regex("^[^@ ]+@[^@ ]+\\.[^@ ]+$", var.budget_email))
    error_message = "budget_email must be an email address."
  }
}

variable "monthly_budget_usd" {
  description = "Alert level, not a spending cap. AWS Budgets does not stop usage."
  type        = number
  default     = 1
}
