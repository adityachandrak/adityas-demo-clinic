# The cost breaker: if someone floods the API, it switches itself off before AWS's free allowance ends.
# AWS gives 400,000 GB-seconds of Lambda free each month. The API has 1 GB, so one second is one GB-second.

locals {
  # 12,500 a day stays below that in every month, with room for the background functions.
  free_seconds_per_day = 12500
}

data "archive_file" "breaker" {
  type             = "zip"
  source_file      = "${path.module}/breaker.py"
  output_path      = "${path.module}/.build/breaker.zip"
  output_file_mode = "0644"
}

data "aws_iam_policy_document" "breaker" {
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.breaker.arn}:*"]
  }

  # It can switch the API off. It cannot read, change or start anything.
  statement {
    actions   = ["lambda:PutFunctionConcurrency"]
    resources = [aws_lambda_function.api.arn]
  }
}

resource "aws_iam_role" "breaker" {
  name               = "${var.project}-breaker"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

resource "aws_iam_role_policy" "breaker" {
  name   = "breaker"
  role   = aws_iam_role.breaker.id
  policy = data.aws_iam_policy_document.breaker.json
}

resource "aws_cloudwatch_log_group" "breaker" {
  name              = "/aws/lambda/${var.project}-breaker"
  retention_in_days = 7
}

resource "aws_lambda_function" "breaker" {
  function_name    = "${var.project}-breaker"
  role             = aws_iam_role.breaker.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "breaker.handler"
  filename         = data.archive_file.breaker.output_path
  source_code_hash = data.archive_file.breaker.output_base64sha256
  memory_size      = 128
  timeout          = 20

  environment {
    variables = {
      API_FUNCTION = aws_lambda_function.api.function_name
    }
  }

  depends_on = [aws_iam_role_policy.breaker, aws_cloudwatch_log_group.breaker]
}

# Looks every minute at the last 24 hours.
resource "aws_cloudwatch_metric_alarm" "breaker" {
  alarm_name          = "${var.project}-breaker"
  alarm_description   = "The API used a full day of free compute, so it was switched off. To switch it on: scripts/breaker.sh on"
  namespace           = "AWS/Lambda"
  metric_name         = "Duration"
  dimensions          = { FunctionName = aws_lambda_function.api.function_name }
  statistic           = "Sum"
  period              = 86400
  evaluation_periods  = 1
  threshold           = local.free_seconds_per_day * 1000 # The metric counts milliseconds.
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_lambda_function.breaker.arn, aws_sns_topic.alerts.arn]
}

resource "aws_lambda_permission" "breaker" {
  statement_id   = "CostAlarm"
  action         = "lambda:InvokeFunction"
  function_name  = aws_lambda_function.breaker.function_name
  principal      = "lambda.alarms.cloudwatch.amazonaws.com"
  source_account = data.aws_caller_identity.current.account_id
  source_arn     = aws_cloudwatch_metric_alarm.breaker.arn
}
