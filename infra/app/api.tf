locals {
  gemini_key_name = "/${var.project}/gemini-api-key"
}

# backend/build.sh fills backend/dist. Run it before every plan.
data "archive_file" "api" {
  type        = "zip"
  source_dir  = "${path.module}/../../backend/dist"
  output_path = "${path.module}/.build/api.zip"
  excludes    = ["**/__pycache__/**", "**/.DS_Store"]

  # The same bytes on a Mac and on GitHub, so moving between them never looks like a change.
  output_file_mode = "0644"
}

data "aws_iam_policy_document" "lambda_trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "api" {
  name               = "${var.project}-api"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

# Named actions on one table, one user pool and one private bucket, nothing wider.
data "aws_iam_policy_document" "api" {
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.api.arn}:*"]
  }

  statement {
    actions = [
      "dynamodb:GetItem", "dynamodb:BatchGetItem", "dynamodb:Query",
      "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem",
    ]
    resources = [aws_dynamodb_table.clinic.arn, "${aws_dynamodb_table.clinic.arn}/index/GSI1"]
  }

  # Uploads are signed with this role, so it may write visitor files and read both kinds.
  statement {
    actions   = ["s3:PutObject", "s3:GetObject"]
    resources = ["${aws_s3_bucket.reports.arn}/visitor/*"]
  }

  statement {
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.reports.arn}/samples/*"]
  }

  statement {
    actions   = ["cognito-idp:AdminInitiateAuth"]
    resources = [aws_cognito_user_pool.clinic.arn]
  }

  # Visitors' own accounts: sign in with or without an authenticator app, start again when an address was never
  # confirmed, and delete my account.
  statement {
    actions = [
      "cognito-idp:AdminInitiateAuth", "cognito-idp:AdminRespondToAuthChallenge",
      "cognito-idp:AdminGetUser", "cognito-idp:AdminDeleteUser",
    ]
    resources = [aws_cognito_user_pool.members.arn]
  }

  # The API may announce events, but only under its own name.
  statement {
    actions   = ["events:PutEvents"]
    resources = ["arn:aws:events:${var.aws_region}:${data.aws_caller_identity.current.account_id}:event-bus/default"]

    condition {
      test     = "StringEquals"
      variable = "events:source"
      values   = ["clinic.api"]
    }
  }

  # The Gemini key. scripts/set-gemini-key.sh puts it there; Terraform never sees its value.
  statement {
    actions   = ["ssm:GetParameter"]
    resources = ["arn:aws:ssm:${var.aws_region}:${data.aws_caller_identity.current.account_id}:parameter${local.gemini_key_name}"]
  }
}

resource "aws_iam_role_policy" "api" {
  name   = "api"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${var.project}-api"
  retention_in_days = 7
}

resource "aws_lambda_function" "api" {
  function_name                  = "${var.project}-api"
  role                           = aws_iam_role.api.arn
  runtime                        = "python3.13"
  architectures                  = ["arm64"]
  handler                        = "main.handler"
  filename                       = data.archive_file.api.output_path
  source_code_hash               = data.archive_file.api.output_base64sha256
  memory_size                    = 1024 # More memory also means more CPU, so a cold start is shorter.
  timeout                        = 28   # The assistant may think for a while. CloudFront waits 30 seconds.
  reserved_concurrent_executions = var.api_reserved_concurrency

  environment {
    variables = {
      TABLE_NAME            = aws_dynamodb_table.clinic.name
      REPORTS_BUCKET        = aws_s3_bucket.reports.id
      USER_POOL_ID          = aws_cognito_user_pool.clinic.id
      CLIENT_ID             = aws_cognito_user_pool_client.web.id
      MEMBERS_POOL_ID       = aws_cognito_user_pool.members.id
      MEMBERS_CLIENT_ID     = aws_cognito_user_pool_client.members.id
      MEMBERS_CLIENT_SECRET = aws_cognito_user_pool_client.members.client_secret
      DEMO_PASSWORD         = local.demo_password
      GEMINI_KEY_NAME       = local.gemini_key_name
    }
  }

  depends_on = [aws_iam_role_policy.api, aws_cloudwatch_log_group.api]
}

# AWS_IAM means the URL refuses everyone except a signed CloudFront request.
resource "aws_lambda_function_url" "api" {
  function_name      = aws_lambda_function.api.function_name
  authorization_type = "AWS_IAM"
}

resource "aws_lambda_permission" "cloudfront_url" {
  statement_id           = "CloudFrontInvokeUrl"
  action                 = "lambda:InvokeFunctionUrl"
  function_name          = aws_lambda_function.api.function_name
  principal              = "cloudfront.amazonaws.com"
  source_arn             = aws_cloudfront_distribution.site.arn
  function_url_auth_type = "AWS_IAM"
}

resource "aws_lambda_permission" "cloudfront_invoke" {
  statement_id  = "CloudFrontInvokeFunction"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "cloudfront.amazonaws.com"
  source_arn    = aws_cloudfront_distribution.site.arn
}

# --- Database ---------------------------------------------------------------

# Always-free DynamoDB covers 25 read and 25 write units a month, shared by the
# table and its index. 10 + 10 of each stays inside and acts as a hard ceiling.
resource "aws_dynamodb_table" "clinic" {
  name           = "${var.project}-clinic"
  billing_mode   = "PROVISIONED"
  read_capacity  = 10
  write_capacity = 10
  hash_key       = "PK"
  range_key      = "SK"

  attribute {
    name = "PK"
    type = "S"
  }

  attribute {
    name = "SK"
    type = "S"
  }

  attribute {
    name = "GSI1PK"
    type = "S"
  }

  attribute {
    name = "GSI1SK"
    type = "S"
  }

  global_secondary_index {
    name            = "GSI1"
    projection_type = "ALL"
    read_capacity   = 10
    write_capacity  = 10

    key_schema {
      attribute_name = "GSI1PK"
      key_type       = "HASH"
    }

    key_schema {
      attribute_name = "GSI1SK"
      key_type       = "RANGE"
    }
  }

  ttl {
    attribute_name = "ttl"
    enabled        = true
  }
}
