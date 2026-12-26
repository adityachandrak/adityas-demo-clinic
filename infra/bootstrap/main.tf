data "aws_caller_identity" "current" {}

locals {
  state_bucket = "${var.project}-tfstate-${data.aws_caller_identity.current.account_id}"

  # Repositories created after 15 July 2026 send this immutable subject, with
  # numeric IDs. A deleted and re-registered name can therefore never match.
  github_repository = "${var.github_owner}@${var.github_owner_id}/${var.github_repo}@${var.github_repo_id}"

  oidc_provider_arn = (
    var.create_github_oidc_provider
    ? aws_iam_openid_connect_provider.github[0].arn
    : data.aws_iam_openid_connect_provider.github[0].arn
  )
}

# --- Cost alert -------------------------------------------------------------

resource "aws_budgets_budget" "monthly" {
  name         = "${var.project}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 10
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.budget_email]
  }
}

# --- Terraform remote state -------------------------------------------------

resource "aws_s3_bucket" "state" {
  bucket = local.state_bucket

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256" # S3-managed keys are free; a KMS key costs money monthly.
    }
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "state" {
  bucket     = aws_s3_bucket.state.id
  depends_on = [aws_s3_bucket_versioning.state]

  rule {
    id     = "expire-old-state"
    status = "Enabled"
    filter {}

    noncurrent_version_expiration {
      noncurrent_days = 30
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

data "aws_iam_policy_document" "state_tls_only" {
  statement {
    sid       = "DenyPlainHttp"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "state" {
  bucket     = aws_s3_bucket.state.id
  policy     = data.aws_iam_policy_document.state_tls_only.json
  depends_on = [aws_s3_bucket_public_access_block.state]
}

# --- GitHub Actions to AWS, without stored access keys ----------------------

resource "aws_iam_openid_connect_provider" "github" {
  count = var.create_github_oidc_provider ? 1 : 0

  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]

  # Other projects in this account may rely on it too.
  lifecycle {
    prevent_destroy = true
  }
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_github_oidc_provider ? 0 : 1
  url   = "https://token.actions.githubusercontent.com"
}

# Two roles. A release waits for approval in the "production" environment and may only replace code.
# The other role only looks, for plans and the daily comparison, and runs without approval.
locals {
  github_roles = {
    deploy = "repo:${local.github_repository}:environment:production"
    read   = "repo:${local.github_repository}:ref:refs/heads/main"
  }

  account   = data.aws_caller_identity.current.account_id
  functions = "arn:aws:lambda:${var.aws_region}:${local.account}:function:${var.project}-*"
  site      = "arn:aws:s3:::${var.project}-site-${local.account}"
}

data "aws_iam_policy_document" "github_trust" {
  for_each = local.github_roles

  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [local.oidc_provider_arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # Exact match: this one repository, and either the approved environment or the main branch.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [each.value]
    }
  }
}

resource "aws_iam_role" "github_deploy" {
  name                 = "${var.project}-github-deploy"
  description          = "Assumed by GitHub Actions on the main branch"
  assume_role_policy   = data.aws_iam_policy_document.github_trust["deploy"].json
  max_session_duration = 3600
}

resource "aws_iam_role" "github_read" {
  name                 = "${var.project}-github-read"
  description          = "Lets GitHub Actions compare AWS with the code. It cannot change anything."
  assume_role_policy   = data.aws_iam_policy_document.github_trust["read"].json
  max_session_duration = 3600
}

data "aws_iam_policy_document" "github_state" {
  statement {
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.state.arn]
  }

  statement {
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.state.arn}/app/*"]
  }

  statement {
    sid       = "ReleaseStateLock"
    actions   = ["s3:DeleteObject"]
    resources = ["${aws_s3_bucket.state.arn}/app/*.tflock"]
  }
}

resource "aws_iam_role_policy" "github_state" {
  name   = "terraform-state"
  role   = aws_iam_role.github_deploy.id
  policy = data.aws_iam_policy_document.github_state.json
}

# A release changes the website's files and the functions' code. No permissions, no database, no sign-in.
data "aws_iam_policy_document" "github_release" {
  statement {
    actions   = ["lambda:Get*", "lambda:List*", "lambda:UpdateFunctionCode"]
    resources = [local.functions]
  }

  statement {
    actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = [local.site]
  }

  statement {
    actions = [
      "s3:GetObject", "s3:GetObjectTagging", "s3:GetObjectAttributes",
      "s3:PutObject", "s3:PutObjectTagging", "s3:DeleteObject",
    ]
    resources = ["${local.site}/*"]
  }

  # Terraform looks up AWS's own ready-made CloudFront policies by name.
  statement {
    actions   = ["cloudfront:Get*", "cloudfront:List*"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "github_release" {
  name   = "release"
  role   = aws_iam_role.github_deploy.id
  policy = data.aws_iam_policy_document.github_release.json
}

# Settings of this project only. No visitor data, no files, and not the Gemini key.
data "aws_iam_policy_document" "github_read" {
  statement {
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.state.arn]
  }

  statement {
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.state.arn}/app/*"]
  }

  statement {
    actions   = ["lambda:Get*", "lambda:List*"]
    resources = [local.functions]
  }

  statement {
    actions = [
      "s3:ListBucket", "s3:GetBucket*", "s3:GetLifecycleConfiguration", "s3:GetEncryptionConfiguration",
      "s3:GetReplicationConfiguration", "s3:GetAccelerateConfiguration", "s3:ListTagsForResource",
    ]
    resources = [local.site, "arn:aws:s3:::${var.project}-reports-${var.aws_region}"]
  }

  statement {
    actions = ["s3:GetObject", "s3:GetObjectTagging", "s3:GetObjectAttributes"]
    resources = [
      "${local.site}/*",
      "arn:aws:s3:::${var.project}-reports-${var.aws_region}/samples/*",
    ]
  }

  statement {
    actions   = ["dynamodb:Describe*", "dynamodb:ListTagsOfResource", "dynamodb:GetResourcePolicy"]
    resources = ["arn:aws:dynamodb:${var.aws_region}:${local.account}:table/${var.project}-*"]
  }

  statement {
    actions = [
      "iam:GetRole", "iam:GetRolePolicy", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies", "iam:ListRoleTags",
    ]
    resources = ["arn:aws:iam::${local.account}:role/${var.project}-*"]
  }

  statement {
    actions   = ["events:DescribeRule", "events:ListTargetsByRule", "events:ListTagsForResource"]
    resources = ["arn:aws:events:${var.aws_region}:${local.account}:rule/${var.project}-*"]
  }

  statement {
    actions   = ["sqs:GetQueueAttributes", "sqs:GetQueueUrl", "sqs:ListQueueTags"]
    resources = ["arn:aws:sqs:${var.aws_region}:${local.account}:${var.project}-*"]
  }

  statement {
    actions   = ["sns:GetTopicAttributes", "sns:GetSubscriptionAttributes", "sns:ListTagsForResource"]
    resources = ["arn:aws:sns:${var.aws_region}:${local.account}:${var.project}-*"]
  }

  # Descriptions of the sign-in settings. Listing or reading users is not included.
  statement {
    actions = [
      "cognito-idp:DescribeUserPool", "cognito-idp:DescribeUserPoolClient", "cognito-idp:GetUserPoolMfaConfig",
      "cognito-idp:GetGroup", "cognito-idp:ListTagsForResource",
    ]
    resources = ["arn:aws:cognito-idp:${var.aws_region}:${local.account}:userpool/*"]
  }

  # These services do not support narrower permissions for looking.
  statement {
    actions = [
      "cloudfront:Get*", "cloudfront:List*", "cloudfront:DescribeFunction",
      "cloudwatch:DescribeAlarms", "cloudwatch:GetDashboard", "cloudwatch:ListTagsForResource",
      "logs:DescribeLogGroups", "logs:ListTagsForResource",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "github_read" {
  name   = "read"
  role   = aws_iam_role.github_read.id
  policy = data.aws_iam_policy_document.github_read.json
}

# Terraform looks at the database and other settings again before a release, so this role may look at them too.
resource "aws_iam_role_policy" "github_release_look" {
  name   = "look"
  role   = aws_iam_role.github_deploy.id
  policy = data.aws_iam_policy_document.github_read.json
}
