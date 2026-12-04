from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import boto3
import jwt
from botocore.stub import Stubber
from cryptography.hazmat.primitives.asymmetric import rsa

from orbit_replay.catalog.fixtures import fixture
from orbit_replay.cloud.persistence import S3Outputs
from orbit_replay.cloud.workflow import AWSWorkflow
from orbit_replay.http.identity import APPROVE, READ, EntraIdentity, InvalidToken
from orbit_replay.recovery.model import Approval
from orbit_replay.recovery.planning import make_plan
from orbit_replay.recovery.store import new_approval


def test_entra_approval_scope_needs_app_role_and_catalog_has_own_audience():
    identity = object.__new__(EntraIdentity)
    identity.tenant, identity.api_audience, identity.catalog_audience, subject = [
        str(uuid4()) for _ in range(4)
    ]
    identity.issuer = f"https://login.microsoftonline.com/{identity.tenant}/v2.0"
    identity.grants = {subject: ["lake-surface"]}
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    identity.keys = SimpleNamespace(
        get_signing_key_from_jwt=lambda _: SimpleNamespace(key=private.public_key())
    )
    now = datetime.now(UTC)
    payload = {
        "oid": subject,
        "tid": identity.tenant,
        "aud": identity.api_audience,
        "iss": identity.issuer,
        "iat": now,
        "nbf": now,
        "exp": now + timedelta(minutes=5),
        "scp": f"{READ} {APPROVE}",
    }

    def encode(**changes):
        return jwt.encode({**payload, **changes}, private, algorithm="RS256")

    assert identity.authenticate(encode()).scopes == {READ}
    assert identity.authenticate(encode(roles=["Orbit.Approver"])).scopes == {READ, APPROVE}
    try:
        identity.authenticate(encode(), catalog=True)
    except InvalidToken:
        pass
    else:
        raise AssertionError("An API token must not be accepted by the catalog.")
    result = identity.authenticate(
        encode(aud=identity.catalog_audience, azp=identity.api_audience, scp="Catalog.Read"),
        catalog=True,
    )
    assert result.subject == subject and result.datasets == {"lake-surface"}


def test_duplicate_step_functions_execution_resolves_the_existing_execution():
    sfn = boto3.client(
        "stepfunctions", region_name="us-east-1", aws_access_key_id="test", aws_secret_access_key="test"
    )
    plan = make_plan(fixture())
    approved = new_approval(plan.id, "operator", Approval(note="Retry known failures."))
    machine = "arn:aws:states:us-east-1:123456789012:stateMachine:orbit"
    execution = machine.replace(":stateMachine:", ":execution:") + ":" + plan.id
    expected = {"stateMachineArn": machine, "name": plan.id, "input": plan.model_dump_json()}
    with Stubber(sfn) as stub:
        stub.add_client_error("start_execution", "ExecutionAlreadyExists", expected_params=expected)
        stub.add_response(
            "describe_execution",
            {
                "executionArn": execution,
                "stateMachineArn": machine,
                "name": plan.id,
                "status": "RUNNING",
                "startDate": datetime.now(UTC),
            },
            {"executionArn": execution},
        )
        recorded = []
        workflow = AWSWorkflow(sfn, machine, S3Outputs(None, "test-bucket"), recorded.append)
        assert workflow.dispatch(plan, approved).status == "running"
        assert recorded == [plan.id]
        stub.assert_no_pending_responses()


def test_scheduled_snowflake_rotation_finalizes_idempotently():
    from orbit_replay.cloud.rotation import Rotation

    stages = {"active": ["AWSCURRENT"], "pending": ["AWSPENDING"]}
    operations = []
    client = SimpleNamespace(
        describe_secret=lambda **_: {"VersionIdsToStages": stages, "RotationEnabled": True},
        update_secret_version_stage=lambda **params: operations.append(params),
    )
    rotation = Rotation(client, "reader", "admin")
    event = {"SecretId": "reader", "ClientRequestToken": "pending", "Step": "finish_secret"}
    rotation.run(event)
    assert operations == [
        {
            "SecretId": "reader",
            "VersionStage": "AWSCURRENT",
            "MoveToVersionId": "pending",
            "RemoveFromVersionId": "active",
        }
    ]
    stages["pending"] = ["AWSCURRENT"]
    rotation.run(event)
    assert len(operations) == 1
