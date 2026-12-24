resource "aws_sns_topic" "alerts" {
  name = "${var.project}-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

locals {
  alarms = {
    api-errors = {
      namespace  = "AWS/Lambda"
      metric     = "Errors"
      dimensions = { FunctionName = aws_lambda_function.api.function_name }
      statistic  = "Sum"
      text       = "The API crashed at least once in five minutes."
    }
    api-5xx = {
      namespace  = "AWS/Lambda"
      metric     = "Url5xxCount"
      dimensions = { FunctionName = aws_lambda_function.api.function_name }
      statistic  = "Sum"
      text       = "The API answered at least one request with a server error."
    }
    reset-errors = {
      namespace  = "AWS/Lambda"
      metric     = "Errors"
      dimensions = { FunctionName = aws_lambda_function.reset.function_name }
      statistic  = "Sum"
      text       = "The demo data reset failed."
    }
    api-throttles = {
      namespace  = "AWS/Lambda"
      metric     = "Throttles"
      dimensions = { FunctionName = aws_lambda_function.api.function_name }
      statistic  = "Sum"
      text       = "The API hit its concurrency ceiling and refused requests."
    }
    failed-jobs = {
      namespace  = "AWS/SQS"
      metric     = "ApproximateNumberOfMessagesVisible"
      dimensions = { QueueName = aws_sqs_queue.jobs_failed.name }
      statistic  = "Maximum"
      text       = "A background job failed three times."
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "this" {
  for_each = local.alarms

  alarm_name          = "${var.project}-${each.key}"
  alarm_description   = each.value.text
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  dimensions          = each.value.dimensions
  statistic           = each.value.statistic
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}
