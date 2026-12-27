# Fills the table with fictional data and undoes visitors' changes every night.
# It has its own role and no URL, so only this account can start it.

data "aws_iam_policy_document" "reset" {
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.reset.arn}:*"]
  }

  statement {
    actions   = ["dynamodb:Scan", "dynamodb:BatchWriteItem"]
    resources = [aws_dynamodb_table.clinic.arn]
  }

  statement {
    actions = [
      "cognito-idp:AdminCreateUser", "cognito-idp:AdminSetUserPassword",
      "cognito-idp:AdminAddUserToGroup", "cognito-idp:AdminGetUser",
    ]
    resources = [aws_cognito_user_pool.clinic.arn]
  }

  statement {
    actions   = ["cognito-idp:ListUsers", "cognito-idp:ListUsersInGroup", "cognito-idp:AdminDeleteUser"]
    resources = [aws_cognito_user_pool.members.arn]
  }
}

resource "aws_iam_role" "reset" {
  name               = "${var.project}-reset"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

resource "aws_iam_role_policy" "reset" {
  name   = "reset"
  role   = aws_iam_role.reset.id
  policy = data.aws_iam_policy_document.reset.json
}

resource "aws_cloudwatch_log_group" "reset" {
  name              = "/aws/lambda/${var.project}-reset"
  retention_in_days = 7
}

resource "aws_lambda_function" "reset" {
  function_name    = "${var.project}-reset"
  role             = aws_iam_role.reset.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "seed.handler"
  filename         = data.archive_file.api.output_path
  source_code_hash = data.archive_file.api.output_base64sha256
  memory_size      = 256
  timeout          = 900

  environment {
    variables = {
      TABLE_NAME      = aws_dynamodb_table.clinic.name
      USER_POOL_ID    = aws_cognito_user_pool.clinic.id
      MEMBERS_POOL_ID = aws_cognito_user_pool.members.id
      DEMO_PASSWORD   = local.demo_password
      DB_ATTEMPTS     = "12" # The table is small, so a reset waits its turn.
    }
  }

  depends_on = [aws_iam_role_policy.reset, aws_cloudwatch_log_group.reset]
}

resource "aws_cloudwatch_event_rule" "reset" {
  name                = "${var.project}-reset"
  description         = "Every night at 03:30 India time"
  schedule_expression = "cron(0 22 * * ? *)"
}

resource "aws_cloudwatch_event_target" "reset" {
  rule = aws_cloudwatch_event_rule.reset.name
  arn  = aws_lambda_function.reset.arn
}

resource "aws_lambda_permission" "reset" {
  statement_id  = "NightlyReset"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.reset.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.reset.arn
}
