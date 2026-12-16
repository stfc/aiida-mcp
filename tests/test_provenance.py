"""Tests for the provenance graph tool."""

import pytest
from aiida import orm
from aiida.engine import calcfunction, run_get_node, workfunction
from mcp.server.mcpserver.exceptions import ToolError

from aiida_mcp import provenance


@calcfunction
def add(x, y):
    """Add two numbers, for use as a test process node."""
    return x + y


@calcfunction
def double(x):
    """Double a number, for use as a test process node."""
    return x * 2


@workfunction
def add_then_double(x, y):
    """Call add then double, for use as a test workflow node."""
    return double(add(x, y))


@pytest.fixture
def chain(aiida_profile_clean):
    """Run add(1, 2) -> double, returning (x, y, add_node, sum, double_node, result)."""
    x, y = orm.Int(1).store(), orm.Int(2).store()
    total, add_node = run_get_node(add, x=x, y=y)
    result, double_node = run_get_node(double, x=total)
    return x, y, add_node, total, double_node, result


def _edges(graph):
    return {(e["source"], e["target"], e["link_type"]) for e in graph["edges"]}


def test_depth_one_around_process(chain):
    """A process node's depth-1 graph contains its inputs and outputs."""
    x, y, add_node, total, double_node, _ = chain
    graph = provenance.get_provenance_graph(add_node.pk)

    pks = {n["pk"] for n in graph["nodes"]}
    assert pks == {x.pk, y.pk, add_node.pk, total.pk}
    assert _edges(graph) == {
        (x.pk, add_node.pk, "input_calc"),
        (y.pk, add_node.pk, "input_calc"),
        (add_node.pk, total.pk, "create"),
    }
    assert graph["root"] == add_node.pk
    assert graph["truncated"] is False

    root = next(n for n in graph["nodes"] if n["is_root"])
    assert root["process_state"] == "finished"
    assert root["exit_status"] == 0
    assert next(n for n in graph["nodes"] if n["pk"] == x.pk)["value"] == 1


def test_descendants_of_data_node(chain):
    """Following descendants from an input reaches the end of the chain."""
    x, _, add_node, total, double_node, result = chain
    graph = provenance.get_provenance_graph(x.pk, ancestor_depth=0, descendant_depth=4)
    pks = {n["pk"] for n in graph["nodes"]}
    assert {x.pk, add_node.pk, total.pk, double_node.pk, result.pk} <= pks


def test_ancestors_only(chain):
    """With descendant_depth=0, only ancestors are followed."""
    *_, double_node, result = chain
    graph = provenance.get_provenance_graph(
        double_node.pk, ancestor_depth=1, descendant_depth=0
    )
    pks = {n["pk"] for n in graph["nodes"]}
    assert result.pk not in pks
    assert len(pks) == 2


def test_workflow_call_links(aiida_profile_clean):
    """A workflow's descendants include call links to its sub-processes."""
    _, wf_node = run_get_node(add_then_double, x=orm.Int(1), y=orm.Int(2))
    graph = provenance.get_provenance_graph(wf_node.pk, ancestor_depth=0)
    types = {e["link_type"] for e in graph["edges"]}
    assert "call_calc" in types
    assert "return" in types


def test_max_nodes_truncates(chain):
    """Reaching max_nodes stops adding nodes and flags truncation."""
    _, _, add_node, *_ = chain
    graph = provenance.get_provenance_graph(add_node.pk, max_nodes=2)
    assert graph["node_count"] == 2
    assert graph["truncated"] is True
    pks = {n["pk"] for n in graph["nodes"]}
    for edge in graph["edges"]:
        assert edge["source"] in pks and edge["target"] in pks


def test_mermaid_format(chain):
    """Mermaid output includes every node."""
    _, _, add_node, *_ = chain
    graph = provenance.get_provenance_graph(add_node.pk, output_format="mermaid")
    assert graph["rendered"].startswith("flowchart LR")
    for node in graph["nodes"]:
        assert f"n{node['pk']}" in graph["rendered"]


def test_dot_format_builtin_fallback(chain, monkeypatch):
    """Without graphviz, DOT comes from the built-in renderer."""
    monkeypatch.setattr(provenance, "_graphviz_available", lambda: False)
    _, _, add_node, *_ = chain
    graph = provenance.get_provenance_graph(add_node.pk, output_format="dot")
    assert graph["renderer"] == "builtin"
    assert graph["rendered"].startswith("digraph provenance")
    for node in graph["nodes"]:
        assert f"n{node['pk']}" in graph["rendered"]


def test_dot_format_uses_aiida_graph(chain):
    """With graphviz installed, DOT comes from AiiDA's Graph, same nodes and edges."""
    pytest.importorskip("graphviz")
    _, _, add_node, *_ = chain
    graph = provenance.get_provenance_graph(add_node.pk, output_format="dot")
    assert graph["renderer"] == "aiida"
    dot = graph["rendered"]
    assert dot.lstrip().startswith("digraph")
    for node in graph["nodes"]:
        assert f"N{node['pk']}" in dot
    for edge in graph["edges"]:
        assert f"N{edge['source']} -> N{edge['target']}" in dot
    assert "penwidth=6" in dot


def test_dot_aiida_respects_truncation(chain):
    """AiiDA's renderer only draws the nodes kept under max_nodes."""
    pytest.importorskip("graphviz")
    x, y, add_node, total, *_ = chain
    graph = provenance.get_provenance_graph(
        add_node.pk, max_nodes=2, output_format="dot"
    )
    drawn = {pk for pk in (x.pk, y.pk, total.pk) if f"N{pk} " in graph["rendered"]}
    assert len(drawn) == 1


def test_json_has_no_rendering(chain):
    """The default json format does not include a rendered field."""
    _, _, add_node, *_ = chain
    assert "rendered" not in provenance.get_provenance_graph(add_node.pk)


def test_missing_node_raises(aiida_profile_clean):
    """An unknown PK raises a ToolError."""
    with pytest.raises(ToolError, match="No node with pk 999999"):
        provenance.get_provenance_graph(999999)


@pytest.mark.parametrize(
    "kwargs",
    [{"ancestor_depth": -1}, {"max_nodes": 0}, {"output_format": "png"}],
)
def test_invalid_arguments_raise(chain, kwargs):
    """Out-of-range arguments raise a ToolError."""
    _, _, add_node, *_ = chain
    with pytest.raises(ToolError):
        provenance.get_provenance_graph(add_node.pk, **kwargs)
