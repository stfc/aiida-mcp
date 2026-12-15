"""Tests for serialised tool execution (SerialMCPServer)."""

import asyncio
import threading
import time

from mcp.server.mcpserver import MCPServer

from aiida_mcp import connection, server
from aiida_mcp.serial import SerialMCPServer


def _overlapping_calls(mcp: MCPServer) -> bool:
    """Run two sleeping tools concurrently and report whether they overlapped."""
    active = 0
    max_active = 0
    counter_lock = threading.Lock()

    def slow(tag: str) -> str:
        """Sleep briefly, recording how many calls are running at once."""
        nonlocal active, max_active
        with counter_lock:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.2)
        with counter_lock:
            active -= 1
        return tag

    mcp.add_tool(slow)

    async def run_both():
        await asyncio.gather(
            mcp.call_tool("slow", {"tag": "a"}), mcp.call_tool("slow", {"tag": "b"})
        )

    asyncio.run(run_both())
    return max_active > 1


def test_plain_server_runs_sync_tools_concurrently():
    """Control: the plain MCPServer does overlap parallel sync tool calls."""
    assert _overlapping_calls(MCPServer("plain"))


def test_serial_server_runs_sync_tools_one_at_a_time():
    """SerialMCPServer queues parallel sync tool calls instead of overlapping them."""
    assert not _overlapping_calls(SerialMCPServer("serial"))


def test_serial_server_keeps_tool_schema():
    """Wrapping a tool leaves its name, description and input schema unchanged."""

    def tool(pk: int, label: str | None = None) -> dict:
        """Do something with a node."""
        return {"pk": pk, "label": label}

    plain, serial = MCPServer("plain"), SerialMCPServer("serial")
    plain.add_tool(tool)
    serial.add_tool(tool)
    (plain_tool,) = asyncio.run(plain.list_tools())
    (serial_tool,) = asyncio.run(serial.list_tools())

    assert serial_tool.model_dump() == plain_tool.model_dump()
    plain_result = asyncio.run(plain.call_tool("tool", {"pk": 3}))
    serial_result = asyncio.run(serial.call_tool("tool", {"pk": 3}))
    assert serial_result.model_dump() == plain_result.model_dump()
    assert '"pk": 3' in serial_result.content[0].text


def test_serial_server_leaves_async_tools_unwrapped():
    """Async tools are registered as-is, since they don't run in worker threads."""

    async def atool() -> str:
        """Return a constant, asynchronously."""
        return "ok"

    mcp = SerialMCPServer("serial")
    mcp.add_tool(atool)
    assert mcp._tool_manager.get_tool("atool").fn is atool


def test_all_server_tools_are_serialised():
    """Every sync tool on the real server, core or plugin, holds the tool lock."""
    for tool in server.mcp._tool_manager.list_tools():
        assert hasattr(tool.fn, "__wrapped__"), tool.name


def test_tool_calling_ensure_profile_does_not_deadlock():
    """A serialised tool can take the profile lock while holding the tool lock."""
    mcp = SerialMCPServer("serial")

    def tool() -> bool:
        """Load the profile from inside a tool call."""
        connection.ensure_profile()
        return True

    mcp.add_tool(tool)
    result = asyncio.run(asyncio.wait_for(mcp.call_tool("tool", {}), timeout=30))
    assert result.structured_content == {"result": True}
