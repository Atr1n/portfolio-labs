import os
from collections.abc import Callable

import httpx

from .fixtures import fixture
from .model import Evidence

LoadEvidence = Callable[[str], Evidence]


class MissingRun(LookupError):
    pass


class CatalogUnavailable(RuntimeError):
    pass


def seeded_catalog(run_id: str) -> Evidence:
    evidence = fixture()
    if run_id != evidence.manifest.id:
        raise MissingRun
    return evidence


def cloud_catalog(run_id: str) -> Evidence:
    evidence = seeded_catalog(run_id)
    if secret_arn := os.getenv("ORBIT_SNOWFLAKE_SECRET"):
        from .snowflake import history_reader

        history = history_reader(secret_arn)(run_id)
        if not history:
            raise CatalogUnavailable("Warehouse history has not been loaded.")
        evidence = Evidence(manifest=evidence.manifest, history=history)
    return evidence


def delegated_catalog(url: str, token: str) -> LoadEvidence:
    def load(run_id: str) -> Evidence:
        try:
            with httpx.Client(timeout=8, follow_redirects=False) as client:
                response = client.get(
                    f"{url.rstrip('/')}/catalog/runs/{run_id}",
                    headers={"Authorization": f"Bearer {token}"},
                )
            if response.status_code == 404:
                raise MissingRun
            if response.status_code == 403:
                raise PermissionError
            response.raise_for_status()
            return Evidence.model_validate_json(response.content)
        except (httpx.HTTPError, ValueError) as error:
            raise CatalogUnavailable("The delegated catalog could not be reached.") from error

    return load
