locals {
  trusted_services = {
    agent     = "bedrock-agentcore.amazonaws.com"
    api       = "lambda.amazonaws.com"
    execution = "ecs-tasks.amazonaws.com"
    worker    = "ecs-tasks.amazonaws.com"
    workflow  = "states.amazonaws.com"
  }
  aws_arn    = "arn:${local.partition}"
  agent_name = replace("${var.name}_agent", "-", "_")
  agentcore  = "${local.aws_arn}:bedrock-agentcore:${var.region}:${local.account}"
}

resource "aws_iam_role" "service" {
  for_each = local.trusted_services
  name     = "${var.name}-${each.key}"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [merge(
      { Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = each.value } },
      each.key == "api" ? {} : { Condition = merge(
        { StringEquals = { "aws:SourceAccount" = local.account } },
        each.key == "agent" ? { ArnLike = { "aws:SourceArn" = "${local.agentcore}:*" } } : {},
      ) },
    )]
  })
}

resource "aws_iam_role_policy" "agent" {
  role = aws_iam_role.service["agent"].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
      { Effect = "Allow", Action = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"], Resource = local.repository_arns },
      { Effect = "Allow", Action = ["bedrock:InvokeModel"], Resource = var.bedrock_model_arns },
      {
        Effect   = "Allow", Action = ["logs:CreateLogGroup", "logs:DescribeLogStreams", "logs:PutResourcePolicy"],
        Resource = "${local.aws_arn}:logs:${var.region}:${local.account}:log-group:/aws/bedrock-agentcore/runtimes/${local.agent_name}-*"
      },
      {
        Effect   = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"],
        Resource = "${local.aws_arn}:logs:${var.region}:${local.account}:log-group:/aws/bedrock-agentcore/runtimes/${local.agent_name}-*:log-stream:*"
      },
      {
        Effect   = "Allow", Action = ["logs:DescribeLogGroups"],
        Resource = "${local.aws_arn}:logs:${var.region}:${local.account}:log-group:*"
      },
      {
        Effect   = "Allow",
        Action   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords", "xray:GetSamplingRules", "xray:GetSamplingTargets"],
        Resource = "*"
      },
      {
        Effect = "Allow", Action = ["bedrock-agentcore:GetWorkloadAccessToken"],
        Resource = [
          "${local.agentcore}:workload-identity-directory/default",
          "${local.agentcore}:workload-identity-directory/default/workload-identity/${local.agent_name}-*",
        ]
      },
      {
        Effect    = "Allow", Action = ["cloudwatch:PutMetricData"], Resource = "*",
        Condition = { StringEquals = { "cloudwatch:namespace" = "bedrock-agentcore" } }
      }
    ]
  })
}

resource "aws_iam_role_policy" "api" {
  role = aws_iam_role.service["api"].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"],
        Resource = "${aws_cloudwatch_log_group.services["api"].arn}:*"
      },
      { Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], Resource = aws_dynamodb_table.state.arn },
      { Effect = "Allow", Action = ["s3:GetObject"], Resource = "${aws_s3_bucket.outputs.arn}/reports/*" },
      {
        Effect   = "Allow", Action = ["bedrock-agentcore:InvokeAgentRuntime"],
        Resource = [aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn, "${aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn}/*"]
      },
      { Effect = "Allow", Action = ["states:StartExecution"], Resource = aws_sfn_state_machine.replay.arn },
      {
        Effect   = "Allow", Action = ["states:DescribeExecution"],
        Resource = "${local.aws_arn}:states:${var.region}:${local.account}:execution:${aws_sfn_state_machine.replay.name}:*"
      },
      {
        Effect   = "Allow", Action = ["secretsmanager:GetSecretValue"],
        Resource = compact([var.entra_secret_arn, var.snowflake_secret_arn])
      }
    ]
  })
}

resource "aws_iam_role_policy" "worker" {
  role = aws_iam_role.service["worker"].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["s3:ListBucket"], Resource = aws_s3_bucket.outputs.arn },
      {
        Effect   = "Allow", Action = ["s3:GetObject"],
        Resource = ["${aws_s3_bucket.outputs.arn}/artifacts/*", "${aws_s3_bucket.outputs.arn}/reports/*"]
      },
      {
        Effect    = "Allow", Action = ["s3:PutObject"],
        Resource  = ["${aws_s3_bucket.outputs.arn}/artifacts/*", "${aws_s3_bucket.outputs.arn}/reports/*"],
        Condition = { StringEquals = { "s3:if-none-match" = "*" } }
      }
    ]
  })
}

resource "aws_iam_role_policy" "execution" {
  role = aws_iam_role.service["execution"].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
      {
        Effect   = "Allow", Action = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"],
        Resource = local.repository_arns
      },
      {
        Effect   = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"],
        Resource = "${aws_cloudwatch_log_group.services["worker"].arn}:*"
      }
    ]
  })
}

resource "aws_iam_role_policy" "workflow" {
  role = aws_iam_role.service["workflow"].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["ecs:RunTask"], Resource = aws_ecs_task_definition.worker.arn },
      { Effect = "Allow", Action = ["ecs:DescribeTasks", "ecs:StopTask"], Resource = "*" },
      {
        Effect    = "Allow", Action = ["iam:PassRole"],
        Resource  = [aws_iam_role.service["worker"].arn, aws_iam_role.service["execution"].arn],
        Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } }
      },
      {
        Effect   = "Allow", Action = ["events:PutTargets", "events:PutRule", "events:DescribeRule"],
        Resource = "${local.aws_arn}:events:${var.region}:${local.account}:rule/StepFunctionsGetEventsForECSTaskRule"
      },
      {
        Effect = "Allow",
        Action = [
          "logs:CreateLogDelivery", "logs:GetLogDelivery", "logs:UpdateLogDelivery", "logs:DeleteLogDelivery",
          "logs:ListLogDeliveries", "logs:PutResourcePolicy", "logs:DescribeResourcePolicies",
          "logs:DescribeLogGroups", "xray:PutTraceSegments", "xray:PutTelemetryRecords",
          "xray:GetSamplingRules", "xray:GetSamplingTargets"
        ],
        Resource = "*"
      }
    ]
  })
}
