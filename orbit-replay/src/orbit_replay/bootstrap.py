import logging
import os

import boto3
from mangum import Mangum

from orbit_replay.agent.diagnosis import LocalAgent
from orbit_replay.agent.runtime import HostedAgent, bedrock_agent
from orbit_replay.catalog.access import cloud_catalog, delegated_catalog, seeded_catalog
from orbit_replay.cloud.persistence import DynamoStore, S3Outputs
from orbit_replay.cloud.workflow import AWSWorkflow
from orbit_replay.http.api import create_app
from orbit_replay.http.identity import EntraIdentity, LocalIdentity, state_dir
from orbit_replay.recovery.store import SQLiteStore


def local_app():
    root = state_dir()
    logging.basicConfig(level=logging.INFO)
    identity = LocalIdentity((root / "identity.key").read_bytes())
    store = SQLiteStore(root / "replay.db")
    store.initialize()
    agent = bedrock_agent() if os.getenv("ORBIT_BEDROCK_MODEL") else LocalAgent()
    return create_app(
        identity=identity, store=store, workflow=store, agent=agent, read_evidence=seeded_catalog
    )


def lambda_app():
    logging.getLogger("orbit_replay").setLevel(logging.INFO)
    identity = EntraIdentity()
    store = DynamoStore(boto3.resource("dynamodb").Table(os.environ["ORBIT_TABLE"]))
    workflow = AWSWorkflow(
        boto3.client("stepfunctions"),
        os.environ["ORBIT_STATE_MACHINE"],
        S3Outputs(boto3.client("s3"), os.environ["ORBIT_BUCKET"]),
        store.mark_dispatched,
    )
    base = os.environ["ORBIT_CATALOG_URL"]
    return create_app(
        identity=identity,
        store=store,
        workflow=workflow,
        agent=HostedAgent(os.environ["ORBIT_RUNTIME_ARN"]),
        read_evidence=cloud_catalog,
        downstream=lambda token: delegated_catalog(base, token),
    )


_landing = None


def handler(event, context):
    global _landing
    if _landing is None:
        _landing = Mangum(lambda_app(), lifespan="off")
    return _landing(event, context)
