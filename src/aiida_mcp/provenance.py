"""Provenance graph extraction around a process or data node."""

import importlib.util
from collections import deque
from typing import Any, Literal

from aiida import orm
from aiida.common import NotExistent
from mcp.server.mcpserver.exceptions import ToolError

from aiida_mcp import connection

DEFAULT_DEPTH = 1
MAX_DEPTH = 10
DEFAULT_MAX_NODES = 100
MAX_NODES = 500
MAX_VALUE_CHARS = 200

GraphFormat = Literal["json", "mermaid", "dot"]
_FORMATS = ("json", "mermaid", "dot")
# Matches the highlight AiiDA's `Graph` gives origin nodes in `verdi node graph`.
_ORIGIN_NODE_STYLE = {"color": "red", "penwidth": 6}


def get_provenance_graph(
    pk: int,
    ancestor_depth: int = DEFAULT_DEPTH,
    descendant_depth: int = DEFAULT_DEPTH,
    max_nodes: int = DEFAULT_MAX_NODES,
    output_format: GraphFormat = "json",
) -> dict[str, Any]:
    """Build the provenance graph around a node.

    Ancestors are found by following incoming links and descendants by
    following outgoing links, breadth-first, each up to its own depth.

    Parameters
    ----------
    pk : int
        Primary key of the root node (process or data).
    ancestor_depth : int
        Number of link hops to follow backwards (0 disables).
    descendant_depth : int
        Number of link hops to follow forwards (0 disables).
    max_nodes : int
        Maximum number of nodes to include, root included.
    output_format : {"json", "mermaid", "dot"}
        Whether to also return the graph rendered as Mermaid or Graphviz DOT
        source in a ``rendered`` field. DOT is produced with AiiDA's own
        `aiida.tools.visualization.Graph` styling when the `graphviz` package is
        installed, and by a built-in fallback otherwise; ``renderer`` records
        which (``"aiida"`` or ``"builtin"``).

    Returns
    -------
    dict[str, Any]
        The root PK, the node and edge lists, whether the graph was
        truncated by `max_nodes`, and optionally the rendered graph.

    Raises
    ------
    ToolError
        If no node exists with the given PK, or an argument is out of range.
    """
    connection.ensure_profile()
    ancestor_depth = _check_depth("ancestor_depth", ancestor_depth)
    descendant_depth = _check_depth("descendant_depth", descendant_depth)
    if max_nodes < 1:
        raise ToolError(f"max_nodes must be at least 1, got {max_nodes}")
    max_nodes = min(int(max_nodes), MAX_NODES)
    if output_format not in _FORMATS:
        raise ToolError(
            f"output_format must be one of {_FORMATS}, got {output_format!r}"
        )

    try:
        root = orm.load_node(pk)
    except NotExistent as exc:
        raise ToolError(f"No node with pk {pk}") from exc

    included: dict[int, orm.Node] = {root.pk: root}
    edges: dict[tuple[int, int, str, str], None] = {}
    truncated = _walk(root, ancestor_depth, "incoming", included, edges, max_nodes)
    truncated |= _walk(root, descendant_depth, "outgoing", included, edges, max_nodes)

    node_list = [_graph_node(node, node.pk == root.pk) for node in included.values()]
    edge_list = [
        {"source": src, "target": tgt, "link_type": ltype, "link_label": label}
        for (src, tgt, ltype, label) in edges
    ]
    result: dict[str, Any] = {
        "root": root.pk,
        "ancestor_depth": ancestor_depth,
        "descendant_depth": descendant_depth,
        "truncated": truncated,
        "node_count": len(node_list),
        "edge_count": len(edge_list),
        "nodes": node_list,
        "edges": edge_list,
    }
    if output_format == "mermaid":
        result["rendered"] = _to_mermaid(node_list, edge_list)
    elif output_format == "dot":
        if _graphviz_available():
            result["rendered"] = _to_aiida_dot(included, edges, root.pk)
            result["renderer"] = "aiida"
        else:
            result["rendered"] = _to_dot(node_list, edge_list)
            result["renderer"] = "builtin"
    return result


def _graphviz_available() -> bool:
    """Return whether the `graphviz` package used by AiiDA's `Graph` is importable."""
    return importlib.util.find_spec("graphviz") is not None


def _to_aiida_dot(
    included: dict[int, orm.Node],
    edges: dict[tuple[int, int, str, str], None],
    root_pk: int,
) -> str:
    """Render the graph as DOT using AiiDA's own `Graph` styling.

    Only the DOT source is generated, so the Graphviz binaries are not needed.
    """
    from aiida.common.links import LinkType
    from aiida.orm.utils.links import LinkPair
    from aiida.tools.visualization.graph import Graph, default_link_styles

    graph = Graph(node_id_type="pk")
    for pk, node in included.items():
        style = _ORIGIN_NODE_STYLE if pk == root_pk else None
        graph.add_node(node, style_override=style)
    for src, tgt, link_type, label in edges:
        link_pair = LinkPair(LinkType(link_type), label)
        style = default_link_styles(link_pair, add_label=True, add_type=True)
        graph.add_edge(included[src], included[tgt], link_pair, style=style)
    return graph.graphviz.source


def _check_depth(name: str, value: int) -> int:
    if value < 0:
        raise ToolError(f"{name} must be non-negative, got {value}")
    return min(int(value), MAX_DEPTH)


def _walk(
    root: orm.Node,
    depth: int,
    direction: Literal["incoming", "outgoing"],
    included: dict[int, orm.Node],
    edges: dict[tuple[int, int, str, str], None],
    max_nodes: int,
) -> bool:
    """Breadth-first walk in one direction, adding to `included` and `edges`.

    Returns True if any node was skipped because `max_nodes` was reached.
    """
    truncated = False
    visited = {root.pk}
    queue: deque[tuple[orm.Node, int]] = deque([(root, 0)])
    while queue:
        node, level = queue.popleft()
        if level >= depth:
            continue
        links = (
            node.base.links.get_incoming()
            if direction == "incoming"
            else node.base.links.get_outgoing()
        )
        for triple in links.all():
            neighbour = triple.node
            if neighbour.pk not in included:
                if len(included) >= max_nodes:
                    truncated = True
                    continue
                included[neighbour.pk] = neighbour
            src, tgt = (
                (neighbour.pk, node.pk)
                if direction == "incoming"
                else (node.pk, neighbour.pk)
            )
            edges[(src, tgt, triple.link_type.value, triple.link_label)] = None
            if neighbour.pk not in visited:
                visited.add(neighbour.pk)
                queue.append((neighbour, level + 1))
    return truncated


def _graph_node(node: orm.Node, is_root: bool) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "pk": node.pk,
        "uuid": node.uuid,
        "node_type": node.node_type,
        "label": node.label,
        "is_root": is_root,
    }
    if isinstance(node, orm.ProcessNode):
        entry["process_label"] = node.process_label
        state = node.process_state
        entry["process_state"] = state.value if state is not None else None
        entry["exit_status"] = node.exit_status
    elif isinstance(node, orm.Code):
        entry["code_label"] = node.full_label
    elif isinstance(node, orm.BaseType):
        value = node.value
        if isinstance(value, str) and len(value) > MAX_VALUE_CHARS:
            value = value[:MAX_VALUE_CHARS] + "..."
        entry["value"] = value
    return entry


def _display_name(node: dict[str, Any]) -> str:
    if "process_label" in node:
        name = node["process_label"] or node["node_type"]
        state = node.get("process_state")
        if state is not None:
            suffix = (
                f" [{node['exit_status']}]" if node["exit_status"] is not None else ""
            )
            name = f"{name}\n{state}{suffix}"
    elif "code_label" in node:
        name = f"Code\n{node['code_label']}"
    else:
        name = node["node_type"].rstrip(".").split(".")[-1]
        if "value" in node:
            name = f"{name}\n{node['value']}"
    return f"{name}\nPK: {node['pk']}"


def _is_process(node: dict[str, Any]) -> bool:
    return node["node_type"].startswith("process.")


def _to_mermaid(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> str:
    def escape(text: str) -> str:
        return text.replace('"', "#quot;").replace("\n", "<br/>")

    lines = ["flowchart LR"]
    for node in nodes:
        text = escape(_display_name(node))
        shape = f'(["{text}"])' if _is_process(node) else f'["{text}"]'
        lines.append(f"    n{node['pk']}{shape}")
    for edge in edges:
        label = escape(f"{edge['link_type'].upper()}\n{edge['link_label']}")
        lines.append(f'    n{edge["source"]} -->|"{label}"| n{edge["target"]}')
    root = next(node["pk"] for node in nodes if node["is_root"])
    lines.append(f"    style n{root} stroke-width:3px")
    return "\n".join(lines)


def _to_dot(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> str:
    def quote(text: str) -> str:
        return (
            '"'
            + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
            + '"'
        )

    lines = ["digraph provenance {", "    rankdir=LR;"]
    for node in nodes:
        attrs = [f"label={quote(_display_name(node))}"]
        attrs.append("shape=rectangle" if _is_process(node) else "shape=ellipse")
        if node["is_root"]:
            attrs.append("penwidth=3")
        lines.append(f"    n{node['pk']} [{', '.join(attrs)}];")
    for edge in edges:
        label = quote(f"{edge['link_type'].upper()}\n{edge['link_label']}")
        lines.append(f"    n{edge['source']} -> n{edge['target']} [label={label}];")
    lines.append("}")
    return "\n".join(lines)
