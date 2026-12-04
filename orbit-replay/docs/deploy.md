# Deploy and test Orbit Replay on AWS

## Prerequisites

- An AWS account and region with access to Bedrock AgentCore Runtime and a Bedrock model that supports Converse tool use. Provide every model ARN required by that model or inference profile.
- An existing VPC and at least one public subnet with an Internet Gateway route for the Fargate worker. The task receives a public IP for outbound HTTPS and has no ingress rules.
- A same-account, same-region ECR repository with Lambda image-retrieval permissions. An S3 state bucket for Terraform, with server-side encryption and versioning. Use a separate Terraform state key for each environment.
- A Microsoft Entra tenant and three app registrations, configured for v2 OAuth access tokens.

| App | Configuration |
| --- | --- |
| Operator client | Public client with a redirect URI or device code for interactive sign-in. Give it delegated API permissions for `Orbit.Read` and `Orbit.Approve`. |
| Orbit API | Confidential client with the ID URI `api://<api-client-id>`. Expose `Orbit.Read` and `Orbit.Approve` scopes plus an app role named `Orbit.Approver`. Assign the app role only to approved operators. Give the API delegated permission for `Catalog.Read` on the catalog and grant tenant consent. |
| Catalog API | ID URI `api://<catalog-client-id>` and delegated `Catalog.Read` scope. Catalog authentication accepts an access token issued to this audience via the Orbit API app. |

Create a Secrets Manager secret whose JSON contains `client_secret` with the Orbit API app's confidential-client secret. Pass only its ARN to Terraform. Set `dataset_grants` to an object mapping Entra object IDs to the dataset list `["lake-surface"]`. Use a separate viewer and operator for testing.

## Build and deploy

From `orbit-replay/`, authenticate Docker to ECR and set `ORBIT_IMAGE` to the full repository URI.

```sh
export ORBIT_TAG="$(git rev-parse --short HEAD)"
for target in agent worker lambda; do
  docker buildx build --platform linux/arm64 --provenance=false --sbom=false \
    --target "$target" --tag "$ORBIT_IMAGE:$ORBIT_TAG-$target" --push .
done
```

Copy `infra/deployment.tfvars.example` to a private location, fill in the values, and set `TF_VAR_agent_image`, `TF_VAR_worker_image` and `TF_VAR_lambda_image` to the corresponding image URIs if you omit those variables from the file.

```sh
terraform -chdir=infra init \
  -backend-config="bucket=$STATE_BUCKET" -backend-config="key=orbit-replay/terraform.tfstate" \
  -backend-config="region=$AWS_REGION" -backend-config="encrypt=true" -backend-config="use_lockfile=true"
terraform -chdir=infra plan -var-file="$ORBIT_TFVARS" -out=orbit.tfplan
terraform -chdir=infra apply orbit.tfplan
uv run orbit seed-s3 "$(terraform -chdir=infra output -raw artifact_bucket)"
```

The manual **Deploy Orbit Replay** workflow builds the same three images with AWS OIDC and optionally applies the plan. Configure the GitHub environment `orbit-aws` with `AWS_ROLE_ARN`, `AWS_REGION`, `ECR_REPOSITORY` (repository name), `TF_STATE_BUCKET`, and the `ORBIT_TFVARS_JSON` environment secret. Configure the AWS OIDC role to trust only `repo:Atr1n/portfolio-labs:environment:orbit-aws` in its subject claim and `sts.amazonaws.com` in its audience. Set environment protection rules before assigning a deploy role. Keep manually managed secret values outside Terraform and GitHub.

## Attach Snowflake

Run [snowflake.sql](snowflake.sql) in an isolated schema. To load the sample rows, from `orbit-replay/` generate CSV and upload it to a stage using your Snowflake client:

```sh
uv run python -c 'import csv,sys; from orbit_replay.catalog.fixtures import fixture; e=fixture(); w=csv.writer(sys.stdout); w.writerows((e.manifest.id,r.tile,r.outcome,r.code or "") for r in e.history)' > /tmp/orbit-history.csv
```

Give the service role usage on the warehouse, database and schema and SELECT on `ORBIT_EXPORT_HISTORY`. Set `snowflake_secret_arn` to a Secrets Manager JSON document with `account`, `user`, `role`, `warehouse`, `database`, `schema`, `private_key_pem`, and the active `key_slot` (1 or 2). Install the corresponding public key in Snowflake and reserve both public-key slots for this connector.

For automatic rotation, set `snowflake_rotation_admin_secret_arn` to a separate service identity's secret containing `account`, `user`, `role`, `warehouse`, and `private_key_pem`. Grant that role `MODIFY PROGRAMMATIC AUTHENTICATION METHODS` on the reader user only. The rotation function installs the pending key in the unused slot, verifies login, then promotes the secret. Rotate the admin key through its own credential lifecycle.

## Cloud smoke test

Set `API` to `terraform -chdir=infra output -raw api_url`. Sign in as viewer and operator and export Entra access tokens for the Orbit API audience as `VIEWER_TOKEN` and `OPERATOR_TOKEN`. Include `Orbit.Read` for both and `Orbit.Approve` for the operator.

```sh
RUN=lake-surface-2026-11-30
PLAN="$(curl -fsS -X POST -H "Authorization: Bearer $VIEWER_TOKEN" \
  "$API/runs/$RUN/analyses" | jq -r .plan.id)"
curl -sS -o /dev/null -w '%{http_code}\n' -X POST -H "Authorization: Bearer $VIEWER_TOKEN" \
  -H 'Content-Type: application/json' -d '{"note":"Replay upstream timeouts."}' \
  "$API/analyses/$PLAN/approval"
for attempt in 1 2; do
  curl -fsS -X POST -H "Authorization: Bearer $OPERATOR_TOKEN" \
    -H 'Content-Type: application/json' -d '{"note":"Replay upstream timeouts."}' \
    "$API/analyses/$PLAN/approval"
done
curl -fsS -H "Authorization: Bearer $VIEWER_TOKEN" "$API/replays/$PLAN" | jq
```

The viewer's approval returns 403. Both operator requests return the same ID. Query the replay until the worker ends. Expect `succeeded`, `restored: 7` and `present: 240`. Inspect the Lambda, AgentCore and ECS logs by plan or run ID. Set model prices per million tokens to display an estimate alongside token counts. Enable CloudWatch Transaction Search to view the AgentCore OpenTelemetry spans in the console.
