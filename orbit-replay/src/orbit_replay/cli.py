import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

import boto3
import httpx
import uvicorn
from mcp.server.stdio import stdio_server

from orbit_replay.agent.tools import catalog_server
from orbit_replay.catalog.access import seeded_catalog
from orbit_replay.catalog.fixtures import RUN, fixture, render_tile
from orbit_replay.cloud.persistence import S3Outputs
from orbit_replay.http.identity import LOCAL_ACTORS, LocalIdentity, state_dir


def initialize() -> None:
    root = state_dir()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with open(root / "identity.key", "xb", opener=create_private_file) as identity:
            identity.write(os.urandom(48))
    except FileExistsError:
        pass


def create_private_file(path: str | Path, flags: int) -> int:
    return os.open(path, flags, 0o600)


def local_token(actor: str) -> str:
    return LocalIdentity((state_dir() / "identity.key").read_bytes()).issue(actor)


async def stdio_catalog(run: str) -> None:
    server = catalog_server(seeded_catalog(run))
    async with stdio_server() as (incoming, outgoing):
        await server.run(incoming, outgoing, server.create_initialization_options())


def demo(base: str) -> None:
    with httpx.Client(base_url=base, timeout=12, trust_env=False) as client:
        viewer = {"Authorization": f"Bearer {local_token('viewer')}"}
        operator = {"Authorization": f"Bearer {local_token('operator')}"}
        analysis = client.post(f"/runs/{RUN}/analyses", headers=viewer).raise_for_status().json()
        plan = analysis["plan"]
        path = f"/analyses/{plan['id']}/approval"
        body = {"note": "Retry the seven upstream timeouts."}
        denied = client.post(path, headers=viewer, json=body)
        assert denied.status_code == 403
        first = client.post(path, headers=operator, json=body).raise_for_status().json()
        second = (
            client.post(path, headers=operator, json={"note": "Retry after a client timeout."})
            .raise_for_status()
            .json()
        )
        assert first == second
        saved = client.get(f"/replays/{plan['id']}", headers=viewer).raise_for_status().json()
        assert saved["restored"] == 7 and saved["present"] == 240 and saved["status"] == "succeeded"
        print(
            json.dumps(
                {
                    "diagnosis": analysis["diagnosis"],
                    "missing_before": plan["expected"] - plan["present"],
                    "viewer_approval_http_status": denied.status_code,
                    "replay": saved,
                },
                indent=2,
            )
        )


def seed(bucket: str) -> None:
    evidence = fixture()
    outputs = S3Outputs(boto3.client("s3"), bucket)
    for row in evidence.history:
        if row.outcome == "exported":
            outputs.insert(evidence.manifest.id, row.tile, render_tile(evidence.manifest.id, row.tile))
    print(f"Seeded exported tiles for {evidence.manifest.id}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="orbit")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("init")
    server = sub.add_parser("serve")
    server.add_argument("--port", type=int, default=8080)
    token = sub.add_parser("token")
    token.add_argument("actor", choices=list(LOCAL_ACTORS))
    run_demo = sub.add_parser("demo")
    run_demo.add_argument("--url", default="http://127.0.0.1:8080")
    mcp = sub.add_parser("mcp")
    mcp.add_argument("--run", default=RUN)
    storage = sub.add_parser("seed-s3")
    storage.add_argument("bucket")
    args = parser.parse_args()
    try:
        match args.action:
            case "init":
                initialize()
            case "serve":
                uvicorn.run(
                    "orbit_replay.bootstrap:local_app", factory=True, host="127.0.0.1", port=args.port
                )
            case "token":
                print(local_token(args.actor))
            case "demo":
                demo(args.url)
            case "mcp":
                asyncio.run(stdio_catalog(args.run))
            case "seed-s3":
                seed(args.bucket)
    except (OSError, httpx.HTTPError, AssertionError) as error:
        print(f"Orbit command failed: {error}", file=sys.stderr)
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
