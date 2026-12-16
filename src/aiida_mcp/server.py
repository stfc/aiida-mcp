"""MCP server entry point and tool registration."""

import argparse

from aiida_mcp import (
    aiidalab,
    connection,
    nodes,
    plugins,
    processes,
    profiles,
    provenance,
)
from aiida_mcp.serial import SerialMCPServer

# Serialises every tool call: AiiDA's storage session is not thread-safe.
mcp = SerialMCPServer("aiida-mcp")


@mcp.tool()
def ping() -> str:
    """Check that the server is running.

    Returns
    -------
    str
        Always ``"pong"``.
    """
    return "pong"


@mcp.tool()
def get_status() -> dict:
    """Report the AiiDA profile, daemon and broker status.

    Returns
    -------
    dict
        Whether a profile is loaded, the daemon state, and broker
        connectivity.
    """
    return connection.get_status()


@mcp.tool()
def list_processes(
    state: str | None = None,
    label: str | None = None,
    created_after: str | None = None,
    limit: int = 20,
) -> dict:
    """List AiiDA process nodes, newest first.

    Parameters
    ----------
    state : str or None
        One of created, waiting, running, finished, excepted, killed.
    label : str or None
        Exact process label to match.
    created_after : str or None
        ISO date or datetime, e.g. 2026-11-01 or 2026-11-01T09:00:00.
    limit : int
        Maximum number of processes to return (capped at 200).

    Returns
    -------
    dict
        The number of matching processes, the number returned, and a
        summary of each one.
    """
    return processes.list_processes(
        state=state, label=label, created_after=created_after, limit=limit
    )


@mcp.tool()
def get_process(pk: int) -> dict:
    """Show details, inputs and outputs for one process node by PK.

    Parameters
    ----------
    pk : int
        Primary key of the process node.

    Returns
    -------
    dict
        The process's details, plus summaries of its incoming and outgoing
        links.
    """
    return processes.get_process(pk)


@mcp.tool()
def get_process_report(pk: int, limit: int = 100) -> dict:
    """Show the most recent log messages for one process node by PK, oldest first.

    Parameters
    ----------
    pk : int
        Primary key of the process node.
    limit : int
        Maximum number of log entries to return (capped at 1000).

    Returns
    -------
    dict
        The total number of log entries, the number returned, and the log
        entries themselves.
    """
    return processes.get_process_report(pk, limit=limit)


@mcp.tool()
def list_computers() -> dict:
    """List all configured computers.

    Returns
    -------
    dict
        The total number of computers and a summary of each one.
    """
    return nodes.list_computers()


@mcp.tool()
def list_codes(computer: str | None = None, limit: int = 20) -> dict:
    """List codes, optionally only those on one computer.

    Parameters
    ----------
    computer : str or None
        Computer label to filter by.
    limit : int
        Maximum number of codes to return (capped at 200).

    Returns
    -------
    dict
        The number of matching codes, the number returned, and a summary of
        each one.
    """
    return nodes.list_codes(computer=computer, limit=limit)


@mcp.tool()
def query_nodes(
    node_type: str | None = None,
    group: str | None = None,
    extra_key: str | None = None,
    limit: int = 20,
) -> dict:
    """Query nodes, newest first.

    Parameters
    ----------
    node_type : str or None
        Node type prefix, e.g. data.core.int or process.calculation. A
        trailing % is optional.
    group : str or None
        Group label to restrict results to.
    extra_key : str or None
        Only include nodes that have this extras key.
    limit : int
        Maximum number of nodes to return (capped at 200).

    Returns
    -------
    dict
        The number of matching nodes, the number returned, and a summary of
        each one.
    """
    return nodes.query_nodes(
        node_type=node_type, group=group, extra_key=extra_key, limit=limit
    )


@mcp.tool()
def get_node_content(pk: int) -> dict:
    """Return the content of a node, for node types where that is supported.

    Currently supported: SinglefileData (decoded as text when possible;
    content over 1 MB is truncated, and undecodable files are returned
    base64-encoded), Int and Float (returned as their numeric value), Bool
    (returned as true or false), Str (returned as its string), Dict
    (returned as its dictionary), List (returned as its list), and ArrayData
    (returned as its named arrays; arrays over 1000 rows along their first
    axis are truncated).

    Parameters
    ----------
    pk : int
        Primary key of the node.

    Returns
    -------
    dict
        The node's content, in a shape that depends on its type.
    """
    return nodes.get_node_content(pk)


@mcp.tool()
def get_provenance_graph(
    pk: int,
    ancestor_depth: int = 1,
    descendant_depth: int = 1,
    max_nodes: int = 100,
    output_format: str = "json",
) -> dict:
    """Return the AiiDA provenance graph around a process or data node.

    Follows incoming links (inputs, callers, creators) for ancestors and
    outgoing links (outputs, called processes, created data) for
    descendants, breadth-first. Nodes include their PK, type and label;
    process nodes also include process label, state and exit status, and
    simple data nodes (Int, Float, Str, Bool) include their value. Edges give
    source PK, target PK, link type and link label.

    Parameters
    ----------
    pk : int
        Primary key of the root node.
    ancestor_depth : int
        Link hops to follow backwards (0 disables; capped at 10).
    descendant_depth : int
        Link hops to follow forwards (0 disables; capped at 10).
    max_nodes : int
        Maximum number of nodes to include (capped at 500). If reached, the
        result has truncated set to true.
    output_format : str
        "json" for nodes and edges only, or "mermaid" / "dot" to also return
        the graph as Mermaid flowchart or Graphviz DOT source in "rendered".
        DOT uses AiiDA's own provenance styling (as in verdi node graph) when
        the graphviz package is installed; "renderer" says whether AiiDA's
        or the built-in fallback renderer was used.

    Returns
    -------
    dict
        The root PK, nodes, edges, truncation flag and optional rendering.
    """
    return provenance.get_provenance_graph(
        pk,
        ancestor_depth=ancestor_depth,
        descendant_depth=descendant_depth,
        max_nodes=max_nodes,
        output_format=output_format,
    )


@mcp.tool()
def get_aiidalab_status() -> dict:
    """Report whether an AiiDAlab Jupyter server is running locally, and its URL.

    Looks for a running Jupyter server whose working directory looks like an
    AiiDAlab home directory. The returned URL includes the access token.

    Returns
    -------
    dict
        Whether a server is running and, if so, its URL, pid, root
        directory and version.
    """
    return aiidalab.get_status()


@mcp.tool()
def list_aiidalab_apps() -> dict:
    """List installed AiiDAlab apps and which pages they have.

    Returns
    -------
    dict
        A summary of each app installed under the detected server's apps
        directory: its slug, title, and whether it has a main page and/or a
        history page.
    """
    return aiidalab.list_apps()


@mcp.tool()
def get_aiidalab_url(
    app: str | None = None,
    page: str = "main",
    process_uuid: str | None = None,
    process_pk: int | None = None,
) -> dict:
    """Build a URL to the AiiDAlab home page, or an app's main or history page.

    Parameters
    ----------
    app : str or None
        Slug of an installed app, as shown by list_aiidalab_apps. If None,
        builds a URL to the AiiDAlab home page instead.
    page : str
        Either "main" or "history". Ignored when app is None.
    process_uuid : str or None
        If given, scopes the history page to this process by appending it as
        a uuid query parameter. Only valid together with page="history".
        Only takes effect if the target app's history page was built to read
        this parameter; it is not a built-in AiiDAlab mechanism.
    process_pk : int or None
        Like process_uuid, but appended as a pk query parameter instead.
        Ignored if process_uuid is also given.

    Returns
    -------
    dict
        The built URL (with access token and any process query parameters).
    """
    return aiidalab.get_url(
        app=app, page=page, process_uuid=process_uuid, process_pk=process_pk
    )


@mcp.tool()
def list_profiles() -> dict:
    """List all configured AiiDA profiles, showing the current and default ones.

    Returns
    -------
    dict
        The name of the currently loaded profile, the default profile, and
        a summary of every configured profile.
    """
    return profiles.list_profiles()


# create_profile and switch_profile are temporarily disabled. The underlying
# profiles.create_profile / profiles.switch_profile logic and tests are unchanged;
# re-enable by uncommenting these two tool registrations.
#
# @mcp.tool()
# def create_profile(
#     name: str,
#     email: str | None = None,
#     storage_backend: str = profiles.DEFAULT_STORAGE_BACKEND,
#     storage_config: dict | None = None,
#     broker: str = "none",
#     first_name: str | None = None,
#     last_name: str | None = None,
#     institution: str | None = None,
#     set_as_default: bool = False,
# ) -> dict:
#     """Create a new AiiDA profile and initialise its storage.
#
#     This does not switch the server's active profile; call switch_profile for that.
#
#     Parameters
#     ----------
#     name : str
#         Name for the new profile.
#     email : str or None
#         Default user's email. Required unless the storage backend is
#         read-only.
#     storage_backend : str
#         Storage entry point, e.g. core.sqlite_dos (default) or
#         core.psql_dos.
#     storage_config : dict or None
#         Backend-specific configuration, e.g. {"filepath": "/path/to/dir"}
#         for core.sqlite_dos, or database_username/database_password/
#         database_name/repository_uri for core.psql_dos. Unset fields fall
#         back to the defaults.
#     broker : str
#         Message broker to configure: none (default), core.rabbitmq or
#         core.zeromq.
#     first_name : str or None
#         First name for the default user.
#     last_name : str or None
#         Last name for the default user.
#     institution : str or None
#         Institution for the default user.
#     set_as_default : bool
#         Make this the default profile for future server starts.
#
#     Returns
#     -------
#     dict
#         The new profile's name, storage backend, broker backend, and
#         whether it is now the default.
#     """
#     return profiles.create_profile(
#         name=name,
#         email=email,
#         storage_backend=storage_backend,
#         storage_config=storage_config,
#         broker=broker,
#         first_name=first_name,
#         last_name=last_name,
#         institution=institution,
#         set_as_default=set_as_default,
#     )
#
#
# @mcp.tool()
# def switch_profile(name: str) -> dict:
#     """Switch the server's active AiiDA profile and initialise its storage.
#
#     Parameters
#     ----------
#     name : str
#         Name of an existing profile, as shown by list_profiles.
#
#     Returns
#     -------
#     dict
#         The result of list_profiles, reflecting the newly loaded profile.
#     """
#     return profiles.switch_profile(name)


_registered_plugins = plugins.register_all(mcp)


@mcp.tool()
def rescan_plugins() -> dict:
    """Re-check for installed ``aiida_mcp.plugins`` entry points and register new ones.

    Plugin tools are discovered from the ``aiida_mcp.plugins`` entry point group, which
    any installed package can declare in its own metadata. Both AiiDA's and Python's
    entry point lookups are cached for the lifetime of the server process, so a plugin
    package installed after the server started (with its own ``aiida_mcp.plugins``
    entry point already declared in its installed metadata) is not picked up
    automatically. This clears those caches and registers tools for any plugin that has
    since become available; already-registered plugins are left alone.

    Returns
    -------
    dict
        Every plugin entry point currently available, and which of those (if any) were
        newly registered by this call.
    """
    global _registered_plugins
    plugins.clear_entry_point_cache()
    available = plugins.register_all(mcp)
    newly_registered = sorted(set(available) - set(_registered_plugins))
    _registered_plugins = available
    return {"available": available, "newly_registered": newly_registered}


def main() -> None:
    """Parse command-line arguments and run the MCP server."""
    parser = argparse.ArgumentParser(description="AiiDA MCP server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default="stdio",
        help="MCP transport to use (default: stdio)",
    )
    parser.add_argument(
        "--port",
        default=8000,
        help="MCP Server Port (default: 8000)",
    )
    args = parser.parse_args()
    mcp.run(transport=args.transport, host="0.0.0.0", port=args.port)


if __name__ == "__main__":
    main()
