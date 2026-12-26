# Private storage for medical reports. Files from visitors are deleted within a day or two and can never
# be downloaded; only the sample files can, through one-minute links that the API signs.

resource "aws_s3_bucket" "reports" {
  # The website's security policy (frontend/app.html) names this bucket, so the name is fixed.
  bucket        = "${var.project}-reports-${var.aws_region}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "reports" {
  bucket                  = aws_s3_bucket.reports.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

data "aws_iam_policy_document" "reports_tls_only" {
  statement {
    sid       = "DenyPlainHttp"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.reports.arn, "${aws_s3_bucket.reports.arn}/*"]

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

resource "aws_s3_bucket_policy" "reports" {
  bucket     = aws_s3_bucket.reports.id
  policy     = data.aws_iam_policy_document.reports_tls_only.json
  depends_on = [aws_s3_bucket_public_access_block.reports]
}

resource "aws_s3_bucket_lifecycle_configuration" "reports" {
  bucket = aws_s3_bucket.reports.id

  rule {
    id     = "delete-visitor-files"
    status = "Enabled"

    filter {
      prefix = "visitor/"
    }

    expiration {
      days = 1
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

resource "aws_s3_bucket_cors_configuration" "reports" {
  bucket = aws_s3_bucket.reports.id

  cors_rule {
    allowed_methods = ["POST"]
    allowed_origins = ["https://${aws_cloudfront_distribution.site.domain_name}"]
    allowed_headers = ["*"]
    max_age_seconds = 3000
  }
}

resource "aws_s3_object" "sample" {
  for_each = fileset("${path.module}/../../backend/samples", "*.pdf")

  bucket       = aws_s3_bucket.reports.id
  key          = "samples/${each.value}"
  source       = "${path.module}/../../backend/samples/${each.value}"
  etag         = filemd5("${path.module}/../../backend/samples/${each.value}")
  content_type = "application/pdf"
}
