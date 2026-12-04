import base64

from botocore.exceptions import ClientError

from orbit_replay.recovery.model import Analysis, Approval, Replay
from orbit_replay.recovery.store import new_approval
from orbit_replay.recovery.worker import checksum_header


class DynamoStore:
    def __init__(self, table):
        self.table = table

    def _get(self, key: str) -> str | None:
        return self.table.get_item(Key={"id": key}, ConsistentRead=True).get("Item", {}).get("document")

    def _create(self, key: str, document: str) -> str:
        try:
            self.table.put_item(
                Item={"id": key, "document": document}, ConditionExpression="attribute_not_exists(id)"
            )
        except self.table.meta.client.exceptions.ConditionalCheckFailedException:
            if (existing := self._get(key)) is None:
                raise
            return existing
        return document

    def analysis(self, plan_id: str) -> Analysis | None:
        body = self._get("analysis#" + plan_id)
        return Analysis.model_validate_json(body) if body else None

    def record(self, analysis: Analysis) -> Analysis:
        return Analysis.model_validate_json(
            self._create("analysis#" + analysis.plan.id, analysis.model_dump_json())
        )

    def approval(self, plan_id: str) -> Replay | None:
        record = self.table.get_item(Key={"id": "approval#" + plan_id}, ConsistentRead=True).get("Item")
        if record is None:
            return None
        approval = Replay.model_validate_json(record["document"])
        return approval.model_copy(update={"status": "running"}) if record.get("dispatched") else approval

    def mark_dispatched(self, plan_id: str) -> None:
        self.table.update_item(
            Key={"id": "approval#" + plan_id},
            ConditionExpression="attribute_exists(id)",
            UpdateExpression="SET dispatched = :yes",
            ExpressionAttributeValues={":yes": True},
        )

    def approve(self, plan_id: str, actor: str, approval: Approval) -> Replay:
        candidate = new_approval(plan_id, actor, approval)
        return Replay.model_validate_json(self._create("approval#" + plan_id, candidate.model_dump_json()))


class S3Outputs:
    def __init__(self, client, bucket: str):
        self.client, self.bucket = client, bucket

    @staticmethod
    def key(run: str, tile: str) -> str:
        return f"artifacts/{run}/{tile}.json"

    def checksum(self, run: str, tile: str) -> str | None:
        try:
            header = self.client.head_object(
                Bucket=self.bucket, Key=self.key(run, tile), ChecksumMode="ENABLED"
            )
            return base64.b64decode(header["ChecksumSHA256"]).hex()
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
                return None
            raise

    def put_once(self, key: str, data: bytes) -> None:
        try:
            self.client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=data,
                IfNoneMatch="*",
                ChecksumSHA256=checksum_header(data),
                ContentType="application/json",
            )
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
                raise

    def insert(self, run: str, tile: str, data: bytes) -> None:
        self.put_once(self.key(run, tile), data)
