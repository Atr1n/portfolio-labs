resource "aws_apigatewayv2_api" "gateway" {
  name          = var.name
  protocol_type = "HTTP"
}

resource "aws_bedrockagentcore_agent_runtime" "agent" {
  agent_runtime_name = replace("${var.name}_agent", "-", "_")
  role_arn           = aws_iam_role.service["agent"].arn

  agent_runtime_artifact {
    container_configuration {
      container_uri = var.agent_image
    }
  }

  network_configuration {
    network_mode = "PUBLIC"
  }

  protocol_configuration {
    server_protocol = "HTTP"
  }

  environment_variables = merge(
    {
      ORBIT_CATALOG_URL                                  = aws_apigatewayv2_api.gateway.api_endpoint
      ORBIT_BEDROCK_MODEL                                = var.bedrock_model_id
      OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT = "false"
    },
    var.model_input_usd_per_million == null ? {} : { ORBIT_INPUT_USD_PER_MILLION = tostring(var.model_input_usd_per_million) },
    var.model_output_usd_per_million == null ? {} : { ORBIT_OUTPUT_USD_PER_MILLION = tostring(var.model_output_usd_per_million) },
  )
  depends_on = [aws_iam_role_policy.agent]
}

resource "aws_ecs_cluster" "worker" {
  name = var.name
}

resource "aws_security_group" "worker" {
  name        = "${var.name}-worker"
  description = "Outbound HTTPS for image pulls and AWS API calls"
  vpc_id      = var.vpc_id
  egress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_ecs_task_definition" "worker" {
  family                   = "${var.name}-worker"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = aws_iam_role.service["execution"].arn
  task_role_arn            = aws_iam_role.service["worker"].arn
  runtime_platform {
    cpu_architecture        = "ARM64"
    operating_system_family = "LINUX"
  }
  container_definitions = jsonencode([{
    name                   = "replay"
    image                  = var.worker_image
    essential              = true
    readonlyRootFilesystem = true
    environment            = [{ name = "ORBIT_BUCKET", value = aws_s3_bucket.outputs.id }]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.services["worker"].name
        awslogs-region        = var.region
        awslogs-stream-prefix = "replay"
      }
    }
  }])
}

resource "aws_sfn_state_machine" "replay" {
  name     = "${var.name}-replay"
  role_arn = aws_iam_role.service["workflow"].arn
  type     = "STANDARD"
  logging_configuration {
    include_execution_data = false
    level                  = "ALL"
    log_destination        = "${aws_cloudwatch_log_group.services["workflow"].arn}:*"
  }
  tracing_configuration {
    enabled = true
  }
  definition = jsonencode({
    StartAt = "ReplayTiles"
    States = {
      ReplayTiles = {
        Type           = "Task"
        Resource       = "arn:${local.partition}:states:::ecs:runTask.sync"
        TimeoutSeconds = 300
        Parameters = {
          Cluster        = aws_ecs_cluster.worker.arn
          TaskDefinition = aws_ecs_task_definition.worker.arn
          LaunchType     = "FARGATE"
          NetworkConfiguration = {
            AwsvpcConfiguration = {
              AssignPublicIp = "ENABLED"
              Subnets        = var.public_subnet_ids
              SecurityGroups = [aws_security_group.worker.id]
            }
          }
          Overrides = {
            ContainerOverrides = [{
              Name = "replay"
              Environment = [{
                Name      = "ORBIT_REPLAY_INPUT"
                "Value.$" = "States.JsonToString($)"
              }]
            }]
          }
        }
        Retry = [{ ErrorEquals = ["AmazonECS.Unknown"], IntervalSeconds = 3, MaxAttempts = 2, BackoffRate = 2 }]
        End   = true
      }
    }
  })
  depends_on = [aws_iam_role_policy.workflow]
}

resource "aws_lambda_function" "api" {
  function_name = var.name
  role          = aws_iam_role.service["api"].arn
  package_type  = "Image"
  image_uri     = var.lambda_image
  architectures = ["arm64"]
  timeout       = 29
  memory_size   = 512
  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.services["api"].name
  }
  environment {
    variables = merge({
      ORBIT_BUCKET               = aws_s3_bucket.outputs.id
      ORBIT_TABLE                = aws_dynamodb_table.state.name
      ORBIT_STATE_MACHINE        = aws_sfn_state_machine.replay.arn
      ORBIT_RUNTIME_ARN          = aws_bedrockagentcore_agent_runtime.agent.agent_runtime_arn
      ORBIT_CATALOG_URL          = aws_apigatewayv2_api.gateway.api_endpoint
      ORBIT_ENTRA_TENANT         = var.entra_tenant_id
      ORBIT_ENTRA_API_CLIENT     = var.entra_api_client_id
      ORBIT_ENTRA_CATALOG_CLIENT = var.entra_catalog_client_id
      ORBIT_ENTRA_GRANTS         = jsonencode(var.dataset_grants)
      ORBIT_ENTRA_SECRET         = var.entra_secret_arn
    }, var.snowflake_secret_arn == null ? {} : { ORBIT_SNOWFLAKE_SECRET = var.snowflake_secret_arn })
  }
  depends_on = [aws_iam_role_policy.api]
}
