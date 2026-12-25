resource "aws_cognito_user_pool" "clinic" {
  name                     = var.project
  user_pool_tier           = "ESSENTIALS"
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]
  mfa_configuration        = "OPTIONAL"

  software_token_mfa_configuration {
    enabled = true
  }

  password_policy {
    minimum_length                   = 12
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = false
    temporary_password_validity_days = 3
  }

  # Visitors use the demo logins. Sign-up stays closed, so the demo never collects real people's accounts.
  admin_create_user_config {
    allow_admin_create_user_only = true
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }
}

resource "aws_cognito_user_group" "role" {
  for_each = toset(["patient", "staff", "accountant", "doctor", "admin"])

  name         = each.value
  user_pool_id = aws_cognito_user_pool.clinic.id
}

resource "aws_cognito_user_pool_client" "web" {
  name            = "web"
  user_pool_id    = aws_cognito_user_pool.clinic.id
  generate_secret = false # A browser cannot keep a secret.
  # The admin flow needs AWS credentials. Only the API has them, for the one-click demo login.
  explicit_auth_flows           = ["ALLOW_USER_SRP_AUTH", "ALLOW_REFRESH_TOKEN_AUTH", "ALLOW_ADMIN_USER_PASSWORD_AUTH"]
  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true

  access_token_validity  = 30
  id_token_validity      = 30
  refresh_token_validity = 1

  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }
}

# Shared by the five demo logins. Nobody types it; the API signs visitors in.
# The value is drawn once, then kept in the private Terraform state.
resource "terraform_data" "demo_password" {
  input = uuid()

  lifecycle {
    ignore_changes = [input]
  }
}

locals {
  demo_password = sensitive("Demo-${terraform_data.demo_password.output}")
}
