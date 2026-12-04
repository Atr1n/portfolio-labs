import json
import os
from functools import lru_cache
from time import time
from uuid import uuid4

import boto3
from anyio import to_thread
from botocore.config import Config
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import Field, SecretStr

from orbit_replay.catalog.access import delegated_catalog
from orbit_replay.catalog.model import Evidence, RunId, Value
from orbit_replay.recovery.model import Diagnosis
from orbit_replay.telemetry import audit, tracer

from .diagnosis import BedrockAgent


class Invocation(Value):
    run_id: RunId
    catalog_access_token: SecretStr = Field(repr=False)


@lru_cache(maxsize=1)
def bedrock_agent():
    def price(name: str) -> float | None:
        return float(value) if (value := os.getenv(name)) else None

    client = boto3.client(
        "bedrock-runtime",
        config=Config(connect_timeout=3, read_timeout=12, retries={"total_max_attempts": 1}),
    )
    return BedrockAgent(
        client.converse,
        os.environ["ORBIT_BEDROCK_MODEL"],
        price("ORBIT_INPUT_USD_PER_MILLION"),
        price("ORBIT_OUTPUT_USD_PER_MILLION"),
    )


class HostedAgent:
    def __init__(self, arn: str):
        self.arn = arn
        self.client = boto3.client(
            "bedrock-agentcore",
            config=Config(connect_timeout=3, read_timeout=25, retries={"total_max_attempts": 1}),
        )

    async def diagnose(self, evidence: Evidence, delegated_token: str | None = None) -> Diagnosis:
        if delegated_token is None:
            raise PermissionError

        def invoke():
            response = self.client.invoke_agent_runtime(
                agentRuntimeArn=self.arn,
                runtimeSessionId=str(uuid4()),
                contentType="application/json",
                accept="application/json",
                payload=json.dumps(
                    {
                        "run_id": evidence.manifest.id,
                        "catalog_access_token": delegated_token,
                    }
                ).encode(),
            )
            with response["response"] as stream:
                return Diagnosis.model_validate_json(stream.read(65_536))

        with tracer().start_as_current_span("agentcore.invoke"):
            return await to_thread.run_sync(invoke, abandon_on_cancel=True)


app = FastAPI(title="Orbit Agent Runtime", docs_url=None, redoc_url=None, openapi_url=None)


@app.exception_handler(RequestValidationError)
async def invalid_invocation(request, error):
    return JSONResponse({"detail": "Invalid invocation."}, status_code=422)


@app.get("/ping")
def ping():
    return {"status": "Healthy", "time_of_last_update": int(time())}


@app.post("/invocations", response_model=Diagnosis)
async def invoke(request: Invocation):
    with tracer().start_as_current_span("agent.diagnose") as span:
        span.set_attribute("orbit.run_id", request.run_id)
        try:
            load = delegated_catalog(
                os.environ["ORBIT_CATALOG_URL"],
                request.catalog_access_token.get_secret_value(),
            )
            evidence = await to_thread.run_sync(load, request.run_id)
            return await bedrock_agent().diagnose(evidence)
        except Exception as error:
            audit("agent.failed", run_id=request.run_id, error_type=type(error).__name__)
            raise HTTPException(502, "Agent diagnosis failed.") from error
