import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import boto3
import httpx
import jwt
from jwt import PyJWKClient

READ = "Orbit.Read"
APPROVE = "Orbit.Approve"
CATALOG = "Catalog.Read"
LOCAL_ISSUER = "urn:orbit:local"
LOCAL_AUDIENCE = "orbit-replay"
LOCAL_ACTORS = {"viewer": [READ], "operator": [READ, APPROVE]}


class InvalidToken(PermissionError):
    pass


class DelegationUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Principal:
    subject: str
    scopes: frozenset[str]
    datasets: frozenset[str]

    def require(self, scope: str, dataset: str) -> None:
        if scope not in self.scopes or dataset not in self.datasets:
            raise PermissionError


class LocalIdentity:
    def __init__(self, key: bytes):
        if len(key) < 32:
            raise ValueError("The local signing key must contain at least 32 bytes.")
        self.key = key

    def authenticate(self, token: str, *, catalog: bool = False) -> Principal:
        if catalog:
            raise InvalidToken
        try:
            claims = jwt.decode(
                token,
                self.key,
                algorithms=["HS256"],
                issuer=LOCAL_ISSUER,
                audience=LOCAL_AUDIENCE,
                options={"require": ["exp", "iat", "sub"]},
            )
            subject = claims["sub"]
            return Principal(subject, frozenset(LOCAL_ACTORS[subject]), frozenset({"lake-surface"}))
        except (jwt.InvalidTokenError, KeyError) as error:
            raise InvalidToken from error

    def delegate(self, token: str) -> None:
        return None

    def issue(self, actor: str) -> str:
        if actor not in LOCAL_ACTORS:
            raise ValueError("Unknown local actor.")
        now = datetime.now(UTC)
        return jwt.encode(
            {
                "sub": actor,
                "iat": now,
                "exp": now + timedelta(minutes=10),
                "aud": LOCAL_AUDIENCE,
                "iss": LOCAL_ISSUER,
            },
            self.key,
            algorithm="HS256",
        )


class EntraIdentity:
    def __init__(self):
        self.tenant = str(UUID(os.environ["ORBIT_ENTRA_TENANT"]))
        self.api_audience = str(UUID(os.environ["ORBIT_ENTRA_API_CLIENT"]))
        self.catalog_audience = str(UUID(os.environ["ORBIT_ENTRA_CATALOG_CLIENT"]))
        self.base = f"https://login.microsoftonline.com/{self.tenant}"
        self.issuer = f"{self.base}/v2.0"
        self.keys = PyJWKClient(f"{self.base}/discovery/v2.0/keys", timeout=4)
        self.grants = json.loads(os.environ["ORBIT_ENTRA_GRANTS"])
        self.secret = os.environ["ORBIT_ENTRA_SECRET"]
        self.secrets = boto3.client("secretsmanager")

    def authenticate(self, token: str, *, catalog: bool = False) -> Principal:
        try:
            claims = jwt.decode(
                token,
                self.keys.get_signing_key_from_jwt(token).key,
                algorithms=["RS256"],
                issuer=self.issuer,
                audience=self.catalog_audience if catalog else self.api_audience,
                options={"require": ["aud", "exp", "iat", "iss", "nbf", "oid", "tid", "scp"]},
            )
            if claims["tid"] != self.tenant or (catalog and claims.get("azp") != self.api_audience):
                raise InvalidToken
            oid = str(UUID(claims["oid"]))
            scopes = frozenset(claims["scp"].split())
            if not catalog and "Orbit.Approver" not in claims.get("roles", []):
                scopes -= {APPROVE}
            return Principal(oid, scopes, frozenset(self.grants.get(oid, [])))
        except (jwt.PyJWTError, ValueError, AttributeError, TypeError) as error:
            raise InvalidToken from error

    def delegate(self, incoming: str) -> str:
        try:
            raw = self.secrets.get_secret_value(SecretId=self.secret)["SecretString"]
            secret = json.loads(raw)["client_secret"]
            with httpx.Client(timeout=6, follow_redirects=False) as client:
                response = client.post(
                    f"{self.base}/oauth2/v2.0/token",
                    data={
                        "client_id": self.api_audience,
                        "client_secret": secret,
                        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                        "requested_token_use": "on_behalf_of",
                        "assertion": incoming,
                        "scope": f"api://{self.catalog_audience}/{CATALOG}",
                    },
                )
                response.raise_for_status()
                result = response.json()["access_token"]
            if not isinstance(result, str) or not result:
                raise ValueError("The delegated access token is missing.")
            return result
        except Exception as error:
            raise DelegationUnavailable("Entra token exchange is unavailable.") from error


def state_dir() -> Path:
    return Path(os.getenv("ORBIT_DATA_DIR", ".orbit"))
