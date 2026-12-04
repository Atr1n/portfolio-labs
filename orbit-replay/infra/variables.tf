variable "region" {
  type = string
}

variable "name" {
  type    = string
  default = "orbit-replay"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,22}$", var.name))
    error_message = "Use lowercase letters, digits and hyphens."
  }
}

variable "vpc_id" {
  type = string
}

variable "public_subnet_ids" {
  type = list(string)
  validation {
    condition     = length(var.public_subnet_ids) > 0
    error_message = "Provide routable public subnets for the Fargate worker."
  }
}

variable "agent_image" {
  type = string
}

variable "worker_image" {
  type = string
}

variable "lambda_image" {
  type = string
}

variable "bedrock_model_id" {
  type = string
}

variable "bedrock_model_arns" {
  type = list(string)
  validation {
    condition     = length(var.bedrock_model_arns) > 0
    error_message = "Supply the selected model or inference profile permissions."
  }
}

variable "model_input_usd_per_million" {
  type    = number
  default = null
}

variable "model_output_usd_per_million" {
  type    = number
  default = null
}

variable "entra_tenant_id" {
  type = string
}

variable "entra_api_client_id" {
  type = string
}

variable "entra_catalog_client_id" {
  type = string
}

variable "entra_secret_arn" {
  type = string
}

variable "dataset_grants" {
  type = map(set(string))
}

variable "snowflake_secret_arn" {
  type    = string
  default = null
}

variable "snowflake_rotation_admin_secret_arn" {
  type    = string
  default = null
}
