# Events from the API wait in a queue, so a failed email never blocks a booking.
# Phase 7 adds the worker that reads it.

resource "aws_sqs_queue" "jobs_failed" {
  name                      = "${var.project}-jobs-failed"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "jobs" {
  name                       = "${var.project}-jobs"
  visibility_timeout_seconds = 60
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.jobs_failed.arn
    maxReceiveCount     = 3
  })
}

resource "aws_cloudwatch_event_rule" "clinic" {
  name        = "${var.project}-events"
  description = "Everything the clinic API announces"

  event_pattern = jsonencode({
    source = ["clinic.api"]
  })
}

resource "aws_cloudwatch_event_target" "jobs" {
  rule = aws_cloudwatch_event_rule.clinic.name
  arn  = aws_sqs_queue.jobs.arn
}

data "aws_iam_policy_document" "jobs" {
  statement {
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.jobs.arn]

    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_cloudwatch_event_rule.clinic.arn]
    }
  }
}

resource "aws_sqs_queue_policy" "jobs" {
  queue_url = aws_sqs_queue.jobs.id
  policy    = data.aws_iam_policy_document.jobs.json
}
