# Automation. The API announces what happened, a clock starts the morning work, and one worker does both.
# EventBridge starts the worker directly: a queue in between would be polled about 650,000 times a month
# while nothing happens, most of the always-free allowance.

resource "aws_cloudwatch_event_rule" "clinic" {
  name        = "${var.project}-events"
  description = "Everything the clinic API announces"

  event_pattern = jsonencode({
    source = ["clinic.api"]
  })
}

resource "aws_cloudwatch_event_target" "worker" {
  rule = aws_cloudwatch_event_rule.clinic.name
  arn  = aws_lambda_function.worker.arn
}

resource "aws_cloudwatch_event_rule" "morning" {
  name                = "${var.project}-morning"
  description         = "Every morning at 08:31 India time"
  schedule_expression = "cron(1 3 * * ? *)"
}

resource "aws_cloudwatch_event_target" "morning" {
  rule = aws_cloudwatch_event_rule.morning.name
  arn  = aws_lambda_function.worker.arn

  input_transformer {
    input_paths    = { id = "$.id" }
    input_template = "{\"id\": <id>, \"source\": \"clinic.schedule\", \"detail-type\": \"morning\", \"detail\": {\"email\": ${var.daily_email}}}"
  }
}

resource "aws_lambda_permission" "worker" {
  for_each = {
    Events  = aws_cloudwatch_event_rule.clinic.arn
    Morning = aws_cloudwatch_event_rule.morning.arn
  }

  statement_id  = each.key
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.worker.function_name
  principal     = "events.amazonaws.com"
  source_arn    = each.value
}

# An event that failed three times lands here and raises an alarm by email.
resource "aws_sqs_queue" "jobs_failed" {
  name                      = "${var.project}-jobs-failed"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

# --- The worker: its own role, no URL ---------------------------------------

data "aws_iam_policy_document" "worker" {
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.worker.arn}:*"]
  }

  statement {
    actions = [
      "dynamodb:GetItem", "dynamodb:BatchGetItem", "dynamodb:Query",
      "dynamodb:PutItem", "dynamodb:DeleteItem",
    ]
    resources = [aws_dynamodb_table.clinic.arn, "${aws_dynamodb_table.clinic.arn}/index/GSI1"]
  }

  # The only email it can send goes to this account's own alert address.
  statement {
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]
  }

  statement {
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.jobs_failed.arn]
  }
}

resource "aws_iam_role" "worker" {
  name               = "${var.project}-worker"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

resource "aws_iam_role_policy" "worker" {
  name   = "worker"
  role   = aws_iam_role.worker.id
  policy = data.aws_iam_policy_document.worker.json
}

resource "aws_cloudwatch_log_group" "worker" {
  name              = "/aws/lambda/${var.project}-worker"
  retention_in_days = 7
}

resource "aws_lambda_function" "worker" {
  function_name    = "${var.project}-worker"
  role             = aws_iam_role.worker.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "worker.handler"
  filename         = data.archive_file.api.output_path
  source_code_hash = data.archive_file.api.output_base64sha256
  memory_size      = 512
  timeout          = 120

  environment {
    variables = {
      TABLE_NAME   = aws_dynamodb_table.clinic.name
      ALERTS_TOPIC = aws_sns_topic.alerts.arn
      DB_ATTEMPTS  = "8" # Nobody waits for the worker, so it can be patient with a small table.
    }
  }

  depends_on = [aws_iam_role_policy.worker, aws_cloudwatch_log_group.worker]
}

resource "aws_lambda_function_event_invoke_config" "worker" {
  function_name                = aws_lambda_function.worker.function_name
  maximum_retry_attempts       = 2
  maximum_event_age_in_seconds = 3600

  destination_config {
    on_failure {
      destination = aws_sqs_queue.jobs_failed.arn
    }
  }
}
