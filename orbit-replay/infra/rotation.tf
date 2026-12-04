locals {
  rotation_enabled = var.snowflake_secret_arn != null && var.snowflake_rotation_admin_secret_arn != null
}

resource "aws_iam_role" "rotation" {
  count = local.rotation_enabled ? 1 : 0
  name  = "${var.name}-rotation"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "lambda.amazonaws.com" } }]
  })
}

resource "aws_iam_role_policy" "rotation" {
  count = local.rotation_enabled ? 1 : 0
  role  = aws_iam_role.rotation[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow",
        Action = ["secretsmanager:DescribeSecret", "secretsmanager:GetSecretValue",
        "secretsmanager:PutSecretValue", "secretsmanager:UpdateSecretVersionStage"],
        Resource = var.snowflake_secret_arn
      },
      { Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = var.snowflake_rotation_admin_secret_arn },
      {
        Effect   = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"],
        Resource = "${aws_cloudwatch_log_group.services["rotation"].arn}:*"
      }
    ]
  })
}

resource "aws_lambda_function" "rotation" {
  count         = local.rotation_enabled ? 1 : 0
  function_name = "${var.name}-snowflake-rotation"
  role          = aws_iam_role.rotation[0].arn
  package_type  = "Image"
  image_uri     = var.lambda_image
  architectures = ["arm64"]
  timeout       = 60
  memory_size   = 512
  image_config {
    command = ["orbit_replay.cloud.rotation.handler"]
  }
  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.services["rotation"].name
  }
  environment {
    variables = {
      ORBIT_SNOWFLAKE_SECRET      = var.snowflake_secret_arn
      ORBIT_ROTATION_ADMIN_SECRET = var.snowflake_rotation_admin_secret_arn
    }
  }
  depends_on = [aws_iam_role_policy.rotation]
}

resource "aws_lambda_permission" "secret" {
  count          = local.rotation_enabled ? 1 : 0
  statement_id   = "SecretsManagerRotation"
  action         = "lambda:InvokeFunction"
  function_name  = aws_lambda_function.rotation[0].function_name
  principal      = "secretsmanager.amazonaws.com"
  source_arn     = var.snowflake_secret_arn
  source_account = local.account
}

resource "aws_secretsmanager_secret_rotation" "snowflake" {
  count               = local.rotation_enabled ? 1 : 0
  secret_id           = var.snowflake_secret_arn
  rotation_lambda_arn = aws_lambda_function.rotation[0].arn
  rotate_immediately  = false
  rotation_rules {
    automatically_after_days = 30
  }
  depends_on = [aws_lambda_permission.secret]
}
