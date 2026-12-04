locals {
  partition = data.aws_partition.current.partition
  account   = data.aws_caller_identity.current.account_id
  repository_arns = distinct([
    for image in [var.agent_image, var.worker_image, var.lambda_image] :
    "arn:${local.partition}:ecr:${var.region}:${local.account}:repository/${split(":", split("@", join("/", slice(split("/", image), 1, length(split("/", image)))))[0])[0]}"
  ])
}

resource "aws_dynamodb_table" "state" {
  name         = "${var.name}-state"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"

  attribute {
    name = "id"
    type = "S"
  }

  point_in_time_recovery {
    enabled = true
  }
}

resource "aws_s3_bucket" "outputs" {
  bucket_prefix = "${var.name}-${local.account}-"
}

resource "aws_s3_bucket_public_access_block" "outputs" {
  bucket                  = aws_s3_bucket.outputs.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "outputs" {
  bucket = aws_s3_bucket.outputs.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "outputs" {
  bucket = aws_s3_bucket.outputs.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_policy" "transport" {
  bucket = aws_s3_bucket.outputs.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.outputs.arn, "${aws_s3_bucket.outputs.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

resource "aws_cloudwatch_log_group" "services" {
  for_each          = toset(["api", "worker", "workflow", "rotation"])
  name              = "/orbit/${var.name}/${each.key}"
  retention_in_days = 14
}
