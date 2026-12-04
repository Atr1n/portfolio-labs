resource "aws_apigatewayv2_stage" "primary" {
  api_id      = aws_apigatewayv2_api.gateway.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_burst_limit = 20
    throttling_rate_limit  = 10
  }
}

resource "aws_apigatewayv2_authorizer" "entra" {
  for_each = {
    operator = var.entra_api_client_id
    catalog  = var.entra_catalog_client_id
  }
  api_id           = aws_apigatewayv2_api.gateway.id
  name             = each.key
  authorizer_type  = "JWT"
  identity_sources = ["$request.header.Authorization"]
  jwt_configuration {
    issuer   = "https://login.microsoftonline.com/${var.entra_tenant_id}/v2.0"
    audience = [each.value]
  }
}

resource "aws_apigatewayv2_integration" "lambda" {
  api_id                 = aws_apigatewayv2_api.gateway.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 29000
}

resource "aws_apigatewayv2_route" "protected" {
  for_each = {
    "GET /runs/{run_id}/manifest"       = { audience = "operator", scope = "Orbit.Read" }
    "POST /runs/{run_id}/analyses"      = { audience = "operator", scope = "Orbit.Read" }
    "GET /analyses/{plan_id}"           = { audience = "operator", scope = "Orbit.Read" }
    "POST /analyses/{plan_id}/approval" = { audience = "operator", scope = "Orbit.Approve" }
    "GET /replays/{plan_id}"            = { audience = "operator", scope = "Orbit.Read" }
    "GET /catalog/runs/{run_id}"        = { audience = "catalog", scope = "Catalog.Read" }
  }
  api_id               = aws_apigatewayv2_api.gateway.id
  route_key            = each.key
  target               = "integrations/${aws_apigatewayv2_integration.lambda.id}"
  authorization_type   = "JWT"
  authorizer_id        = aws_apigatewayv2_authorizer.entra[each.value.audience].id
  authorization_scopes = [each.value.scope]
}

resource "aws_lambda_permission" "gateway" {
  statement_id  = "InvokeFromOrbitGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.gateway.execution_arn}/*/*"
}

output "api_url" {
  value = aws_apigatewayv2_api.gateway.api_endpoint
}

output "artifact_bucket" {
  value = aws_s3_bucket.outputs.id
}
