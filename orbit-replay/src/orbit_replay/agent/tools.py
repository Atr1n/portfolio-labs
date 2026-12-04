from datetime import timedelta

from mcp.server.lowlevel import Server
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import Tool

from orbit_replay.catalog.model import Evidence, HistoryRow, Manifest
from orbit_replay.telemetry import audit, tracer

MANIFEST = "get_manifest"
HISTORY = "get_export_history"
INPUT = {"type": "object", "properties": {}, "additionalProperties": False}
TOOL_DESCRIPTIONS = {
    MANIFEST: "Return the dataset, revision and expected tile IDs for the authorized export run.",
    HISTORY: "Return each tile's export outcome and failure code for the authorized run.",
}


def catalog_server(evidence: Evidence) -> Server:
    server = Server("orbit-catalog")

    @server.list_tools()
    async def list_tools():
        return [
            Tool(name=name, description=description, inputSchema=INPUT)
            for name, description in TOOL_DESCRIPTIONS.items()
        ]

    @server.call_tool()
    async def read_tool(name: str, arguments: dict):
        if name not in TOOL_DESCRIPTIONS or arguments:
            raise ValueError("Unknown catalog tool or arguments.")
        with tracer().start_as_current_span(f"mcp.{name}") as span:
            span.set_attribute("orbit.run_id", evidence.manifest.id)
            audit("catalog.tool_called", run_id=evidence.manifest.id, tool=name)
            if name == MANIFEST:
                return {"manifest": evidence.manifest.model_dump(mode="json")}
            return {"history": [row.model_dump(mode="json") for row in evidence.history]}

    return server


def session(evidence: Evidence):
    return create_connected_server_and_client_session(
        catalog_server(evidence),
        read_timeout_seconds=timedelta(seconds=5),
    )


async def evidence_from_mcp(client) -> Evidence:
    manifest = await call(client, MANIFEST)
    history = await call(client, HISTORY)
    return Evidence(
        manifest=Manifest.model_validate(manifest["manifest"]),
        history=tuple(HistoryRow.model_validate(row) for row in history["history"]),
    )


async def call(client, tool: str, arguments: dict | None = None) -> dict:
    result = await client.call_tool(tool, arguments or {})
    if result.isError or not isinstance(result.structuredContent, dict):
        raise RuntimeError("Catalog MCP returned an error.")
    return result.structuredContent
