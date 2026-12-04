import base64
import json
import logging
import os
import re

import boto3
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from orbit_replay.catalog.snowflake import private_key_der
from orbit_replay.telemetry import audit


def connect(config):
    import snowflake.connector

    return snowflake.connector.connect(
        account=config["account"],
        user=config["user"],
        role=config["role"],
        warehouse=config["warehouse"],
        private_key=private_key_der(config["private_key_pem"]),
        login_timeout=8,
        network_timeout=8,
        socket_timeout=8,
    )


def key_pair() -> tuple[str, str]:
    private = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    public = private.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return pem, base64.b64encode(public).decode()


class Rotation:
    def __init__(self, client, target: str, admin_secret: str):
        self.client, self.target, self.admin_secret = client, target, admin_secret

    def read(self, secret: str, *, stage: str = "AWSCURRENT", version: str | None = None):
        arguments = {"SecretId": secret, "VersionStage": stage}
        if version is not None:
            arguments["VersionId"] = version
        return json.loads(self.client.get_secret_value(**arguments)["SecretString"])

    def create(self, token: str):
        try:
            self.read(self.target, stage="AWSPENDING", version=token)
            return
        except self.client.exceptions.ResourceNotFoundException:
            pass
        current = self.read(self.target)
        if current.get("key_slot") not in (1, 2):
            raise ValueError("The active Snowflake key slot must be 1 or 2.")
        pem, public = key_pair()
        pending = {
            **current,
            "key_slot": 3 - current["key_slot"],
            "private_key_pem": pem,
            "public_key_b64": public,
        }
        self.client.put_secret_value(
            SecretId=self.target,
            ClientRequestToken=token,
            SecretString=json.dumps(pending),
            VersionStages=["AWSPENDING"],
        )

    def apply(self, token: str):
        current = self.read(self.target)
        pending = self.read(self.target, stage="AWSPENDING", version=token)
        admin = self.read(self.admin_secret)
        if (
            pending["key_slot"] not in (1, 2)
            or current["key_slot"] == pending["key_slot"]
            or any(pending[key] != current[key] for key in ("account", "user", "role", "warehouse"))
            or admin["account"] != current["account"]
            or admin["user"] == current["user"]
            or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,127}", current["user"])
        ):
            raise ValueError("The pending key targets an unexpected Snowflake identity or slot.")
        slot = "RSA_PUBLIC_KEY" if pending["key_slot"] == 1 else "RSA_PUBLIC_KEY_2"
        with connect(admin) as conn, conn.cursor() as cursor:
            cursor.execute(f"ALTER USER {current['user']} SET {slot} = %s", (pending["public_key_b64"],))

    def test(self, token: str):
        pending = self.read(self.target, stage="AWSPENDING", version=token)
        with connect(pending) as conn, conn.cursor() as cursor:
            cursor.execute("SELECT CURRENT_USER()")
            if cursor.fetchone()[0] != pending["user"]:
                raise ValueError("The pending key authenticated as a different Snowflake user.")

    def run(self, event: dict) -> None:
        if event["SecretId"] != self.target:
            raise ValueError("The rotation request targets a different secret.")
        token = event["ClientRequestToken"]
        description = self.client.describe_secret(SecretId=self.target)
        versions = description["VersionIdsToStages"]
        stages = versions.get(token, ())
        if "AWSCURRENT" in stages:
            return
        if not description["RotationEnabled"] or "AWSPENDING" not in stages:
            raise ValueError("Secrets Manager has not scheduled this version for rotation.")
        step = event["Step"].replace("_", "").lower()
        if step == "finishsecret":
            current = next(version for version, labels in versions.items() if "AWSCURRENT" in labels)
            self.client.update_secret_version_stage(
                SecretId=self.target,
                VersionStage="AWSCURRENT",
                MoveToVersionId=token,
                RemoveFromVersionId=current,
            )
        else:
            {"createsecret": self.create, "setsecret": self.apply, "testsecret": self.test}[step](token)
        audit("snowflake.rotation_step", step=step)


def handler(event, context):
    logging.getLogger("orbit_replay").setLevel(logging.INFO)
    Rotation(
        boto3.client("secretsmanager"),
        os.environ["ORBIT_SNOWFLAKE_SECRET"],
        os.environ["ORBIT_ROTATION_ADMIN_SECRET"],
    ).run(event)
