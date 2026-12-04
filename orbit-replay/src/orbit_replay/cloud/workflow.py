import logging
import os
from datetime import UTC, datetime, timedelta

import boto3
from botocore.exceptions import ClientError

from orbit_replay.catalog.access import seeded_catalog
from orbit_replay.recovery.model import Plan, Replay
from orbit_replay.recovery.worker import Report, replay
from orbit_replay.telemetry import audit, tracer

from .persistence import S3Outputs


def report_key(plan: Plan) -> str:
    return f"reports/{plan.run_id}/{plan.id}.json"


class AWSWorkflow:
    def __init__(self, step_functions, arn: str, outputs: S3Outputs, dispatch_log):
        self.sfn, self.arn, self.outputs = step_functions, arn, outputs
        self.dispatch_log = dispatch_log

    def dispatch(self, plan: Plan, approval: Replay) -> Replay:
        if datetime.now(UTC) - approval.approved_at > timedelta(days=1):
            return self.status(plan, approval.model_copy(update={"status": "unverified"}))
        try:
            self.sfn.start_execution(stateMachineArn=self.arn, name=plan.id, input=plan.model_dump_json())
        except self.sfn.exceptions.ExecutionAlreadyExists:
            pass
        self.dispatch_log(plan.id)
        return self.status(plan, approval.model_copy(update={"status": "running"}))

    def status(self, plan: Plan, approval: Replay) -> Replay:
        arn = self.arn.replace(":stateMachine:", ":execution:", 1) + ":" + plan.id
        try:
            run = self.sfn.describe_execution(executionArn=arn)
        except self.sfn.exceptions.ExecutionDoesNotExist:
            if approval.status == "queued":
                return approval
            return self.report(plan, approval)
        if run["status"] != "SUCCEEDED":
            status = "running" if run["status"] == "RUNNING" else "failed"
            return approval.model_copy(update={"status": status})
        return self.report(plan, approval)

    def report(self, plan: Plan, approval: Replay) -> Replay:
        try:
            result = self.outputs.client.get_object(Bucket=self.outputs.bucket, Key=report_key(plan))
            with result["Body"] as body:
                report = Report.model_validate_json(body.read(8192))
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] in (403, 404):
                return approval.model_copy(update={"status": "unverified"})
            raise
        except ValueError:
            return approval.model_copy(update={"status": "unverified"})
        valid = report.present == report.expected == plan.expected and report.restored == len(plan.tiles)
        return approval.model_copy(
            update={
                "status": "succeeded" if valid else "unverified",
                "restored": report.restored,
                "present": report.present,
                "report_checksum": report.checksum,
            }
        )


def work() -> None:
    logging.basicConfig(level=logging.INFO)
    plan = Plan.model_validate_json(os.environ["ORBIT_REPLAY_INPUT"])
    outputs = S3Outputs(boto3.client("s3"), os.environ["ORBIT_BUCKET"])
    with tracer().start_as_current_span("replay.worker") as span:
        span.set_attribute("orbit.plan_id", plan.id)
        report = replay(plan, seeded_catalog(plan.run_id).manifest, outputs)
        outputs.put_once(report_key(plan), report.model_dump_json().encode())
        audit("replay.reported", plan_id=plan.id, run_id=plan.run_id, **report.model_dump())


if __name__ == "__main__":
    work()
