"""Pure-Python layered Petri net layout engine (zero external Graphviz binary required).

Computes clean left-to-right Sugiyama-style coordinates for PM4Py Petri nets:
  - Places (with initial/final marking indicators & token counts)
  - Visible activity transitions (auto-sized to full activity label)
  - Silent (tau) transitions (compact dark bars)
  - Connected components layered left-to-right with barycenter crossing minimization
  - Isolated nodes (common in Alpha Miner) arranged neatly in a separate bottom grid
  - Directed arcs classified into forward vs loop/back-edges for legible curve routing
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import networkx as nx


@dataclass
class NodeLayout:
    """Positioned node (place, visible transition, or silent tau transition)."""

    node_id: str
    kind: str  # "place", "transition", "silent"
    label: str
    full_name: str
    x: float  # center x
    y: float  # center y
    width: float
    height: float
    layer: int = 0
    is_initial: bool = False
    is_final: bool = False
    initial_tokens: int = 0
    final_tokens: int = 0
    isolated: bool = False


@dataclass
class EdgeLayout:
    """Directed arc between two positioned nodes."""

    source_id: str
    target_id: str
    is_back_edge: bool = False
    is_long_edge: bool = False
    lane_offset: float = 0.0  # vertical arch offset for back-edges / long spans


@dataclass
class PetriNetLayout:
    """Complete positioned graph ready for Qt QGraphicsScene / PNG / SVG rendering."""

    nodes: dict[str, NodeLayout] = field(default_factory=dict)
    edges: list[EdgeLayout] = field(default_factory=list)
    width: float = 800.0
    height: float = 400.0
    isolated_header_y: float | None = None
    isolated_count: int = 0


def _estimate_transition_width(label: str) -> float:
    """Estimate pixel width for a readable transition box with generous horizontal padding."""
    return max(108.0, min(260.0, len(label) * 8.4 + 36.0))


def _break_cycles_dfs(
    g: nx.DiGraph,
    start_nodes: list[str],
) -> tuple[nx.DiGraph, set[tuple[str, str]]]:
    """Return a DAG copy and the set of back-edges removed via DFS from start_nodes."""
    visited: set[str] = set()
    in_stack: set[str] = set()
    back_edges: set[tuple[str, str]] = set()

    ordered_roots = list(start_nodes)
    # Add zero-in-degree nodes next, then remaining sorted deterministically
    zero_in = sorted(n for n in g.nodes if g.in_degree(n) == 0 and n not in ordered_roots)
    rest = sorted(n for n in g.nodes if n not in ordered_roots and n not in zero_in)
    ordered_roots.extend(zero_in)
    ordered_roots.extend(rest)

    def dfs(u: str) -> None:
        visited.add(u)
        in_stack.add(u)
        # Deterministic neighbor order
        for v in sorted(g.successors(u)):
            if v in in_stack:
                back_edges.add((u, v))
            elif v not in visited:
                dfs(v)
        in_stack.remove(u)

    for root in ordered_roots:
        if root not in visited:
            dfs(root)

    dag = g.copy()
    for u, v in back_edges:
        if dag.has_edge(u, v):
            dag.remove_edge(u, v)
    return dag, back_edges


def compute_petri_net_layout(
    net: Any,
    initial_marking: Any = None,
    final_marking: Any = None,
) -> PetriNetLayout:
    """Compute crisp left-to-right layered coordinates for a PM4Py Petri net."""
    im = initial_marking or {}
    fm = final_marking or {}

    im_names = {str(p.name): int(cnt) for p, cnt in im.items() if int(cnt) > 0}
    fm_names = {str(p.name): int(cnt) for p, cnt in fm.items() if int(cnt) > 0}

    # Build canonical IDs (prefix p_ / t_ to guarantee zero collision between place & transition names)
    obj_to_id: dict[Any, str] = {}
    nodes: dict[str, NodeLayout] = {}

    places_sorted = sorted(net.places, key=lambda p: str(p.name))
    for idx, p in enumerate(places_sorted):
        nid = f"p_{idx}"
        obj_to_id[p] = nid
        pname = str(p.name)
        is_init = pname in im_names
        is_fin = pname in fm_names
        diam = 40.0 if (is_init or is_fin) else 32.0
        short_lbl = ""
        if is_init and is_fin:
            short_lbl = "M₀ / Mf"
        elif is_init:
            short_lbl = "start"
        elif is_fin:
            short_lbl = "end"
        nodes[nid] = NodeLayout(
            node_id=nid,
            kind="place",
            label=short_lbl,
            full_name=pname,
            x=0.0,
            y=0.0,
            width=diam,
            height=diam,
            is_initial=is_init,
            is_final=is_fin,
            initial_tokens=im_names.get(pname, 0),
            final_tokens=fm_names.get(pname, 0),
        )

    trans_sorted = sorted(
        net.transitions,
        key=lambda t: (0 if t.label is not None else 1, str(t.label or t.name)),
    )
    for idx, t in enumerate(trans_sorted):
        nid = f"t_{idx}"
        obj_to_id[t] = nid
        if t.label is not None:
            lbl = str(t.label)
            nodes[nid] = NodeLayout(
                node_id=nid,
                kind="transition",
                label=lbl,
                full_name=f"{lbl} ({t.name})",
                x=0.0,
                y=0.0,
                width=_estimate_transition_width(lbl),
                height=38.0,
            )
        else:
            nodes[nid] = NodeLayout(
                node_id=nid,
                kind="silent",
                label="",
                full_name=f"Silent transition τ ({t.name})",
                x=0.0,
                y=0.0,
                width=16.0,
                height=38.0,
            )

    full_graph = nx.DiGraph()
    for nid in nodes:
        full_graph.add_node(nid)

    raw_edges: list[tuple[str, str]] = []
    seen_edges: set[tuple[str, str]] = set()
    for arc in net.arcs:
        u = obj_to_id.get(arc.source)
        v = obj_to_id.get(arc.target)
        if u is not None and v is not None and (u, v) not in seen_edges:
            seen_edges.add((u, v))
            raw_edges.append((u, v))
            full_graph.add_edge(u, v)

    # Separate truly isolated nodes (degree == 0 and not initial/final marking)
    connected_ids: list[str] = []
    isolated_ids: list[str] = []
    for nid, n in nodes.items():
        if full_graph.degree(nid) == 0 and not n.is_initial and not n.is_final:
            n.isolated = True
            isolated_ids.append(nid)
        else:
            connected_ids.append(nid)

    sub_g = full_graph.subgraph(connected_ids).copy()
    init_ids = [nid for nid in connected_ids if nodes[nid].is_initial]
    final_ids = [nid for nid in connected_ids if nodes[nid].is_final]

    dag, back_edges = _break_cycles_dfs(sub_g, init_ids)

    # Layer assignment via longest path in DAG
    layers_map: dict[str, int] = {}
    for nid in nx.topological_sort(dag):
        preds = list(dag.predecessors(nid))
        if not preds:
            layers_map[nid] = 0
        else:
            layers_map[nid] = max(layers_map[p] + 1 for p in preds)

    # Ensure initial marking places stay at layer 0 if they have no predecessors
    for nid in init_ids:
        if dag.in_degree(nid) == 0:
            layers_map[nid] = 0

    # Push final marking places to the rightmost layer
    if layers_map:
        max_layer = max(layers_map.values())
        for nid in final_ids:
            if dag.out_degree(nid) == 0:
                layers_map[nid] = max_layer

    # Pull source-less non-initial nodes closer to their successors so they don't all stack at layer 0
    for nid in list(layers_map.keys()):
        if nid not in init_ids and dag.in_degree(nid) == 0:
            succs = list(dag.successors(nid))
            if succs:
                min_succ = min(layers_map[s] for s in succs)
                if min_succ > 1:
                    layers_map[nid] = min_succ - 1

    # Group into ordered layer buckets
    max_l = max(layers_map.values()) if layers_map else 0
    layer_buckets: list[list[str]] = [[] for _ in range(max_l + 1)]
    for nid, lv in layers_map.items():
        nodes[nid].layer = lv
        layer_buckets[lv].append(nid)

    for bucket in layer_buckets:
        bucket.sort(key=lambda nid: (0 if nodes[nid].kind == "place" else 1, nodes[nid].label, nid))

    # Barycenter crossing minimization (4 bidirectional sweeps)
    for _ in range(4):
        # Forward sweep
        for lv in range(1, len(layer_buckets)):
            prev_pos = {nid: idx for idx, nid in enumerate(layer_buckets[lv - 1])}
            cur_pos = {nid: idx for idx, nid in enumerate(layer_buckets[lv])}

            def _bary_prev(nid: str, _pp=prev_pos, _cp=cur_pos) -> float:
                nbrs = [_pp[p] for p in dag.predecessors(nid) if p in _pp]
                if nbrs:
                    return sum(nbrs) / len(nbrs)
                return float(_cp.get(nid, 0))

            layer_buckets[lv].sort(key=_bary_prev)

        # Backward sweep
        for lv in range(len(layer_buckets) - 2, -1, -1):
            next_pos = {nid: idx for idx, nid in enumerate(layer_buckets[lv + 1])}
            cur_pos = {nid: idx for idx, nid in enumerate(layer_buckets[lv])}

            def _bary_next(nid: str, _np=next_pos, _cp=cur_pos) -> float:
                nbrs = [_np[s] for s in dag.successors(nid) if s in _np]
                if nbrs:
                    return sum(nbrs) / len(nbrs)
                return float(_cp.get(nid, 0))

            layer_buckets[lv].sort(key=_bary_next)

    # Assign X and Y coordinates to connected nodes
    margin_x = 64.0
    margin_y = 64.0
    col_gap = 64.0
    row_gap = 30.0

    # Compute column x centers
    col_widths = [
        max((nodes[nid].width for nid in bucket), default=40.0)
        for bucket in layer_buckets
    ]
    col_x: list[float] = []
    cur_x = margin_x
    for cw in col_widths:
        col_x.append(cur_x + cw / 2.0)
        cur_x += cw + col_gap

    # Compute column heights and center vertically
    col_heights: list[float] = []
    for bucket in layer_buckets:
        if not bucket:
            col_heights.append(0.0)
        else:
            h_sum = sum(nodes[nid].height for nid in bucket) + row_gap * (len(bucket) - 1)
            col_heights.append(h_sum)

    max_col_h = max(col_heights, default=120.0)
    center_y = margin_y + max_col_h / 2.0

    for lv, bucket in enumerate(layer_buckets):
        if not bucket:
            continue
        total_h = col_heights[lv]
        cur_y = center_y - total_h / 2.0
        for nid in bucket:
            n = nodes[nid]
            n.x = col_x[lv]
            n.y = cur_y + n.height / 2.0
            cur_y += n.height + row_gap

    # Compute bounding box of connected section
    if connected_ids:
        main_max_x = max(nodes[nid].x + nodes[nid].width / 2.0 for nid in connected_ids)
        main_max_y = max(nodes[nid].y + nodes[nid].height / 2.0 for nid in connected_ids)
    else:
        main_max_x = margin_x + 200.0
        main_max_y = margin_y + 60.0

    # Build edge layouts with back-edge / long-span routing offsets
    edge_layouts: list[EdgeLayout] = []
    back_counter = 0
    long_counter = 0
    for u, v in raw_edges:
        if u not in nodes or v not in nodes:
            continue
        lu = nodes[u].layer
        lv = nodes[v].layer
        is_back = (u, v) in back_edges or lv <= lu
        is_long = (not is_back) and (lv - lu > 1)
        lane = 0.0
        if is_back:
            # Alternate curving gently above or below depending on vertical half
            sign = -1.0 if nodes[u].y < center_y else 1.0
            tier = (back_counter % 4) + 1
            lane = sign * (42.0 + tier * 18.0)
            back_counter += 1
        elif is_long:
            sign = -1.0 if (long_counter % 2 == 0) else 1.0
            lane = sign * (24.0 + (long_counter % 3) * 14.0)
            long_counter += 1
        edge_layouts.append(
            EdgeLayout(
                source_id=u,
                target_id=v,
                is_back_edge=is_back,
                is_long_edge=is_long,
                lane_offset=lane,
            )
        )

    # Arrange isolated nodes neatly in a bottom grid (zero overlap!)
    isolated_header_y: float | None = None
    final_max_x = main_max_x
    final_max_y = main_max_y

    if isolated_ids:
        isolated_ids.sort(key=lambda nid: (nodes[nid].label.lower(), nid))
        isolated_header_y = main_max_y + 56.0
        iso_x = margin_x
        iso_y = isolated_header_y + 42.0
        max_row_w = max(main_max_x - margin_x, 760.0)
        gap_x = 18.0
        gap_y = 18.0
        row_h = 0.0
        for nid in isolated_ids:
            n = nodes[nid]
            if iso_x > margin_x and (iso_x - margin_x + n.width) > max_row_w:
                iso_x = margin_x
                iso_y += row_h + gap_y
                row_h = 0.0
            n.x = iso_x + n.width / 2.0
            n.y = iso_y + n.height / 2.0
            iso_x += n.width + gap_x
            row_h = max(row_h, n.height)
            final_max_x = max(final_max_x, n.x + n.width / 2.0)
            final_max_y = max(final_max_y, n.y + n.height / 2.0)

    return PetriNetLayout(
        nodes=nodes,
        edges=edge_layouts,
        width=final_max_x + margin_x,
        height=final_max_y + margin_y + 24.0,
        isolated_header_y=isolated_header_y,
        isolated_count=len(isolated_ids),
    )
