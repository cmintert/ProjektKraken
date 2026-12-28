"""Every assistant must see each tool's fields, also one that cuts large schemas."""

import asyncio
import json

import pytest

from src.core.mcp_access import OPERATION_GROUPS
from src.integrations.mcp.changeset_schema import _CHANGESET
from src.integrations.mcp.tools import create_catalogue

pytestmark = pytest.mark.ci_fast

# openai/codex, codex-rs/tools/src/json_schema/compaction.rs: a larger input
# schema loses its descriptions and then everything nested below three levels.
CLIENT_SCHEMA_BYTES = 5_000


async def unused(tool: str, arguments: dict) -> dict:
    raise AssertionError("No world call expected")


def tools() -> dict:
    listed = asyncio.run(create_catalogue(unused).list_tools())
    return {tool.name: tool for tool in listed}


def test_no_tool_schema_is_large_enough_to_be_cut():
    for name, tool in tools().items():
        size = len(json.dumps(tool.input_schema, separators=(",", ":")).encode())
        assert size <= CLIENT_SCHEMA_BYTES, f"{name}: {size}"


@pytest.mark.parametrize("name", ["validate_changeset", "submit_changeset"])
def test_outline_names_every_operation_and_field(name):
    changeset = tools()[name].input_schema["properties"]["changeset"]
    item = changeset["properties"]["operations"]["items"]
    listing = item["properties"]["operation"]["description"]
    assert item["properties"]["operation"]["enum"] == list(OPERATION_GROUPS)
    for exact in _CHANGESET["properties"]["operations"]["items"]["oneOf"]:
        operation = exact["properties"]["operation"]["const"]
        assert f"{operation}: " in listing
        assert set(exact["properties"]) <= set(item["properties"])


def test_exact_shapes_are_available_as_a_result():
    server = create_catalogue(unused)
    found = asyncio.run(
        server.call_tool("describe_operations", {"operations": ["create_map_state"]})
    ).structured_content
    assert "geometry" in found["data"]["create_map_state"]["properties"]
    assert "oneOf" in found["data"]["create_map_state"]["properties"]["timing"]
    refused = asyncio.run(
        server.call_tool("describe_operations", {"operations": ["delete_map"]})
    ).structured_content
    assert refused["status"] == "INVALID_ARGUMENT"
