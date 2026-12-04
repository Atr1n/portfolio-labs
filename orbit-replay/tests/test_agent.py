import asyncio

import pytest

from orbit_replay.agent.diagnosis import SUBMIT, BedrockAgent
from orbit_replay.agent.tools import HISTORY, MANIFEST
from orbit_replay.catalog.fixtures import MISSING, fixture
from orbit_replay.recovery.planning import InconsistentEvidence


def call(tool, index, payload):
    return {"toolUse": {"name": tool, "toolUseId": f"tool-{index}", "input": payload}}


def converse_with(tiles: list[str]):
    attempts = 0

    def converse(**request):
        nonlocal attempts
        attempts += 1
        assert "bearer-token" not in repr(request)
        if attempts == 1:
            assert {tool["toolSpec"]["name"] for tool in request["toolConfig"]["tools"]} == {
                MANIFEST,
                HISTORY,
                SUBMIT,
            }
            content = [call(MANIFEST, 1, {}), call(HISTORY, 2, {})]
        else:
            outputs = request["messages"][-1]["content"]
            assert len(outputs) == 2 and all(item["toolResult"]["status"] == "success" for item in outputs)
            content = [call(SUBMIT, 3, {"explanation": "Upstream timeouts.", "tiles": tiles})]
        return {
            "usage": {"inputTokens": 1000, "outputTokens": 100},
            "output": {"message": {"role": "assistant", "content": content}},
        }

    return converse


def test_bounded_model_loop_uses_mcp_and_records_cost():
    agent = BedrockAgent(converse_with(sorted(MISSING)), "model-id", 0.50, 1.50)
    result = asyncio.run(agent.diagnose(fixture(), "bearer-token"))
    assert set(result.finding.tiles) == MISSING
    assert result.usage.model_dump() == {
        "calls": 2,
        "input_tokens": 2000,
        "output_tokens": 200,
        "estimated_model_usd": 0.0013,
    }


def test_model_cannot_enlarge_the_verified_replay_plan():
    agent = BedrockAgent(converse_with([*sorted(MISSING), "00-00"]), "model-id", None, None)
    with pytest.raises(InconsistentEvidence, match="does not match"):
        asyncio.run(agent.diagnose(fixture()))
