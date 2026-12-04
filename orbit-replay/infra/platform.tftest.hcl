mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws" }
  }
}

variables {
  region                  = "us-east-1"
  vpc_id                  = "vpc-12345678"
  public_subnet_ids       = ["subnet-12345678"]
  agent_image             = "123456789012.dkr.ecr.us-east-1.amazonaws.com/platform/orbit:test-agent"
  worker_image            = "123456789012.dkr.ecr.us-east-1.amazonaws.com/platform/orbit:test-worker"
  lambda_image            = "123456789012.dkr.ecr.us-east-1.amazonaws.com/platform/orbit:test-lambda"
  bedrock_model_id        = "example-model"
  bedrock_model_arns      = ["arn:aws:bedrock:us-east-1::foundation-model/example-model"]
  entra_tenant_id         = "ade08d39-b27e-4417-9f18-6a561d45838f"
  entra_api_client_id     = "bb3328b4-4a71-408e-9f2d-322dd4e661a3"
  entra_catalog_client_id = "d21313b3-cc5a-4b3e-be01-92e8e1aee275"
  entra_secret_arn        = "arn:aws:secretsmanager:us-east-1:123456789012:secret:orbit-entra-test"
  dataset_grants = {
    "f28f953b-e52c-43df-97c2-d9ede0a45975" = ["lake-surface"]
  }
}

run "validate_platform_boundaries" {
  command = plan

  assert {
    condition     = aws_sfn_state_machine.replay.type == "STANDARD"
    error_message = "Replay must use a Standard workflow with named executions."
  }
  assert {
    condition     = toset(aws_apigatewayv2_route.protected["POST /analyses/{plan_id}/approval"].authorization_scopes) == toset(["Orbit.Approve"])
    error_message = "Approval requires a distinct write scope."
  }
  assert {
    condition     = toset(aws_apigatewayv2_authorizer.entra["catalog"].jwt_configuration[0].audience) == toset([var.entra_catalog_client_id])
    error_message = "The catalog must validate its own token audience."
  }
  assert {
    condition     = length(aws_lambda_function.rotation) == 0
    error_message = "Rotation must stay disabled until both role secrets are configured."
  }
  assert {
    condition     = contains(local.repository_arns, "arn:aws:ecr:us-east-1:123456789012:repository/platform/orbit")
    error_message = "The ECR grant must cover the complete repository path."
  }
}
