"""AiiDA profile loading and status helpers."""

import threading
from typing import Any

from aiida import load_profile
from aiida.engine.daemon.client import get_daemon_client
from aiida.manage import get_manager
from aiida.manage.configuration import get_profile

_lock = threading.Lock()
_tool_lock = threading.RLock()


def lock() -> threading.Lock:
    """Return the lock guarding profile load and switch operations.

    Returns
    -------
    threading.Lock
        The lock used to serialise profile load and switch operations.
    """
    return _lock


def tool_lock() -> threading.RLock:
    """Return the lock serialising MCP tool calls.

    The MCP SDK runs each sync tool in its own worker thread, but AiiDA's storage
    session is not thread-safe, so concurrent tool calls must not touch it at once.
    `aiida_mcp.serial.SerialMCPServer` holds this lock for the whole of every tool
    call. It is separate from `lock`, which tools take via `ensure_profile`, and is
    always acquired before it, so the two cannot deadlock.

    Returns
    -------
    threading.RLock
        The re-entrant lock held for the duration of each tool call.
    """
    return _tool_lock


def ensure_profile() -> None:
    """Load the default AiiDA profile and initialise its storage once, thread-safely."""
    with _lock:
        if get_profile() is None:
            load_profile()
        get_manager().get_profile_storage()


def get_status() -> dict[str, Any]:
    """Report the AiiDA profile, daemon and broker status without raising.

    Returns
    -------
    dict[str, Any]
        Whether a profile is loaded, the daemon state, and broker
        connectivity. If loading the profile fails, only ``profile_loaded``
        and ``error`` are present.
    """
    try:
        ensure_profile()
    except Exception as exc:
        return {"profile_loaded": False, "error": f"{type(exc).__name__}: {exc}"}

    profile = get_profile()
    daemon_running = get_daemon_client(profile.name).is_daemon_running
    status: dict[str, Any] = {
        "profile_loaded": True,
        "profile": profile.name,
        "daemon_running": daemon_running,
        "broker_configured": profile.process_control_backend is not None,
        "broker_connected": None,
    }

    if not daemon_running:
        status["broker_note"] = (
            "Not checked: the daemon is not running, and connecting would block."
        )
        return status

    try:
        get_manager().get_communicator()
        status["broker_connected"] = True
    except Exception as exc:
        status["broker_connected"] = False
        status["broker_error"] = f"{type(exc).__name__}: {exc}"

    return status
