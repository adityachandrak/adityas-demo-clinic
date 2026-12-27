# Accounts that visitors create themselves. They live apart from the five shared demo logins in auth.tf, so nothing
# here can change those. The nightly reset deletes every account that is older than a day.

resource "aws_cognito_user_pool" "members" {
  name                     = "${var.project}-members"
  user_pool_tier           = "ESSENTIALS" # Free up to 10,000 people a month.
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]

  username_configuration {
    case_sensitive = false
  }

  # An authenticator app, for those who turn it on. Codes by email or SMS would cost money.
  mfa_configuration = "OPTIONAL"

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

  # Cognito's own sender: free, and at most 50 emails a day. The API stops at 40.
  verification_message_template {
    default_email_option = "CONFIRM_WITH_CODE"
    email_subject        = "Your code for Aditya's demo clinic"
    email_message        = "Your code is {####}. It works for 24 hours for a new account, and for 1 hour for a new password. This is a portfolio demo, not a real clinic. If you did not ask for it, ignore this email."
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }
}

# Who may approve role requests from real accounts. The API cannot add anyone: only scripts/set-owner.sh can, with a
# person's own AWS login. The nightly reset keeps these accounts.
resource "aws_cognito_user_group" "owner" {
  name         = "owner"
  description  = "Runs this site"
  user_pool_id = aws_cognito_user_pool.members.id
}

resource "aws_cognito_user_pool_client" "members" {
  name         = "api"
  user_pool_id = aws_cognito_user_pool.members.id
  # Only the API holds the secret. Without it nobody can sign up, so nobody can go around the API's limits.
  generate_secret               = true
  explicit_auth_flows           = ["ALLOW_ADMIN_USER_PASSWORD_AUTH"]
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
