import json
from collections.abc import Callable
from functools import lru_cache

import boto3
from cryptography.hazmat.primitives import serialization

from .access import CatalogUnavailable
from .model import HistoryRow


def private_key_der(pem: str) -> bytes:
    key = serialization.load_pem_private_key(pem.encode(), password=None)
    return key.private_bytes(
        serialization.Encoding.DER,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


@lru_cache(maxsize=4)
def history_reader(secret_id: str) -> Callable[[str], tuple[HistoryRow, ...]]:
    import snowflake.connector

    secrets = boto3.client("secretsmanager")

    def load(run_id: str) -> tuple[HistoryRow, ...]:
        try:
            config = json.loads(secrets.get_secret_value(SecretId=secret_id)["SecretString"])
            with (
                snowflake.connector.connect(
                    account=config["account"],
                    user=config["user"],
                    role=config["role"],
                    warehouse=config["warehouse"],
                    database=config["database"],
                    schema=config["schema"],
                    private_key=private_key_der(config["private_key_pem"]),
                    login_timeout=8,
                    network_timeout=8,
                    socket_timeout=8,
                ) as conn,
                conn.cursor() as cursor,
            ):
                cursor.execute(
                    """SELECT tile_id, outcome, failure_code FROM ORBIT_EXPORT_HISTORY
                       WHERE run_id = %s ORDER BY tile_id""",
                    (run_id,),
                    timeout=8,
                )
                return tuple(
                    HistoryRow(tile=tile, outcome=outcome, code=code) for tile, outcome, code in cursor
                )
        except Exception as error:
            raise CatalogUnavailable("Warehouse history could not be read.") from error

    return load
