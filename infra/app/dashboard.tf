# One page in CloudWatch with the health of everything. AWS includes three dashboards for free.

locals {
  charts = [
    ["Requests and errors", "Sum", [
      ["AWS/Lambda", "Invocations", "FunctionName", aws_lambda_function.api.function_name],
      ["AWS/Lambda", "Errors", "FunctionName", aws_lambda_function.api.function_name],
      ["AWS/Lambda", "Url5xxCount", "FunctionName", aws_lambda_function.api.function_name],
    ]],
    ["Answer time, slowest 5% (ms)", "p95", [
      ["AWS/Lambda", "Duration", "FunctionName", aws_lambda_function.api.function_name],
    ]],
    ["Copies running at once (account limit 10)", "Maximum", [
      ["AWS/Lambda", "ConcurrentExecutions"],
    ]],
    ["Automation", "Sum", [
      ["AWS/Lambda", "Invocations", "FunctionName", aws_lambda_function.worker.function_name],
      ["AWS/Lambda", "Errors", "FunctionName", aws_lambda_function.worker.function_name],
      ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", aws_sqs_queue.jobs_failed.name],
    ]],
    ["Database units used", "Sum", [
      ["AWS/DynamoDB", "ConsumedReadCapacityUnits", "TableName", aws_dynamodb_table.clinic.name],
      ["AWS/DynamoDB", "ConsumedWriteCapacityUnits", "TableName", aws_dynamodb_table.clinic.name],
    ]],
    ["Database requests refused", "Sum", [
      ["AWS/DynamoDB", "ReadThrottleEvents", "TableName", aws_dynamodb_table.clinic.name],
      ["AWS/DynamoDB", "WriteThrottleEvents", "TableName", aws_dynamodb_table.clinic.name],
    ]],
  ]
}

resource "aws_cloudwatch_dashboard" "clinic" {
  dashboard_name = var.project

  dashboard_body = jsonencode({
    widgets = [for i, chart in local.charts : {
      type   = "metric"
      x      = (i % 2) * 12
      y      = floor(i / 2) * 6
      width  = 12
      height = 6
      properties = {
        title   = chart[0]
        stat    = chart[1]
        metrics = chart[2]
        region  = var.aws_region
        period  = 300
        view    = "timeSeries"
      }
    }]
  })
}
