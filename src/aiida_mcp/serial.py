"""An MCP server that runs its tool calls one at a time."""

import functools
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.shared._callable_inspection import is_async_callable

from aiida_mcp import connection


def serialised(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap a sync tool function so each call holds `connection.tool_lock`.

    The wrapper keeps `fn`'s name, docstring and signature (via ``__wrapped__``), so
    the tool's generated argument and output schemas are unchanged.

    Parameters
    ----------
    fn : Callable
        The sync tool function to wrap.

    Returns
    -------
    Callable
        The wrapped function.
    """

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        with connection.tool_lock():
            return fn(*args, **kwargs)

    return wrapper


class SerialMCPServer(MCPServer):
    """An `MCPServer` whose sync tools never run concurrently.

    The MCP SDK runs each sync tool call in a worker thread, so a client issuing
    several tool calls in parallel would otherwise access AiiDA's (non-thread-safe)
    storage session from several threads at once, which can corrupt or lock it.
    Every sync tool added to this server, including those registered by
    ``aiida_mcp.plugins`` entry points via ``mcp.tool()``, is wrapped to hold
    `connection.tool_lock` for the whole call, so parallel calls are queued instead.

    Async tools are registered unchanged: they run on the event loop, and must
    serialise their own AiiDA access (e.g. by running it in
    ``anyio.to_thread.run_sync`` under `connection.tool_lock`).
    """

    def add_tool(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        """Add a tool to the server, serialising it if it is sync.

        Parameters
        ----------
        fn : Callable
            The function to register as a tool.
        *args, **kwargs
            Passed on to `MCPServer.add_tool`.
        """
        if not is_async_callable(fn):
            fn = serialised(fn)
        super().add_tool(fn, *args, **kwargs)
