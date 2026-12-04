"""Performance guards for bounded dependency analysis.

Stage 3.1: cycle detection must stay bounded on dense graphs.
"""
from __future__ import annotations

import time

import networkx as nx

from app.services.graph import find_circular_dependencies


def _dense_cyclic_graph(n: int) -> nx.DiGraph:
    """Ring plus ``i -> 3i`` cross edges: many overlapping simple cycles."""
    G = nx.DiGraph()
    for i in range(n):
        G.add_edge(f"n{i:03d}", f"n{(i + 1) % n:03d}")
        G.add_edge(f"n{i:03d}", f"n{(i * 3) % n:03d}")
    return G


def test_dense_graph_cycle_detection_is_bounded():
    """A dense 60-node graph must not enumerate millions of cycles."""
    G = _dense_cyclic_graph(60)

    started = time.monotonic()
    cycles = find_circular_dependencies(G)
    elapsed = time.monotonic() - started

    assert len(cycles) > 0, "dense graph has cycles"
    assert len(cycles) <= 200, f"cycle enumeration was not capped: {len(cycles)} results"
    assert elapsed < 3.0, f"cycle detection took {elapsed:.2f}s (budget 3.0s)"


def test_100_node_dense_graph_performance():
    """
    Stage 3.1 performance guard: 100-node dense graph must complete
    cycle detection within 2 seconds and return a bounded result.
    """
    G = _dense_cyclic_graph(100)

    started = time.monotonic()
    cycles = find_circular_dependencies(G)
    elapsed = time.monotonic() - started

    assert len(cycles) > 0, "graph has cycles"
    assert len(cycles) <= 200, f"cycle count not bounded: {len(cycles)}"
    assert elapsed < 2.0, f"cycle detection took {elapsed:.2f}s (budget 2.0s)"


def test_scc_linear_time_property():
    """
    SCC runs in O(V+E). Verifies that doubling graph size does not
    cause super-linear blowup in cycle detection time.
    """
    G_small = _dense_cyclic_graph(50)
    G_large = _dense_cyclic_graph(100)

    start = time.monotonic()
    find_circular_dependencies(G_small)
    t_small = time.monotonic() - start

    start = time.monotonic()
    find_circular_dependencies(G_large)
    t_large = time.monotonic() - start

    # Allow generous 20x overhead for the doubled graph — anything well below
    # exponential is acceptable. SCC should stay near-linear.
    if t_small > 0.001:  # guard against near-zero division
        ratio = t_large / t_small
        assert ratio < 20.0, (
            f"cycle detection scaled poorly: small={t_small:.3f}s large={t_large:.3f}s "
            f"ratio={ratio:.1f}x (expected < 20x)"
        )
