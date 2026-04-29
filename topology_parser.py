"""
ftth_cmg/topology_parser.py
---------------------------
Tree-sitter parser that reads ftth_topology.py and builds the full
FTTH CMG Instance Layer static graph.

This is the ONLY file that imports tree-sitter. The topology declaration
file (ftth_topology.py) is plain Python with no special dependencies.

How it works
------------
1. Load ftth_topology.py as raw bytes (no import, no exec).
2. Parse with tree-sitter Python grammar.
3. Walk the AST looking for two patterns:

   PATTERN A — decorated function (node declaration)
   ─────────────────────────────────────────────────
   decorated_definition
     decorator
       call
         identifier: "node"
         argument_list
           keyword_argument: type="OLT_PORT"
           keyword_argument: vendor="Nokia"
           ...
     function_definition
       identifier: "OLT_7_P4"

   → Creates a Node(node_id="OLT_7_P4", node_type=NodeType.OLT_PORT, ...)

   PATTERN B — edge() call at module level
   ───────────────────────────────────────
   expression_statement
     call
       identifier: "edge"
       argument_list
         identifier: "OLT_7_P4"    ← src
         identifier: "S14"          ← tgt
         keyword_argument: type="FEEDS_SPLITTER"

   → Creates an Edge(src_id="OLT_7_P4", tgt_id="S14",
                      edge_type=EdgeType.FEEDS_SPLITTER)

4. Schema validation (Type Layer constraint) is applied to every edge.
5. Returns a populated FTTHGraph ready for CMG queries.

Usage
-----
    from ftth_cmg.topology_parser import TopologyParser

    graph = TopologyParser.load("ftth_topology.py")
    print(graph.summary())

    # blast radius query
    affected = graph.blast_radius("OLT_7_P4")
    print(affected)

Run as a script
---------------
    python topology_parser.py ftth_topology.py
"""

from __future__ import annotations

import math
import sys
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Set, Tuple

import tree_sitter_python as tspython
from tree_sitter import Language, Parser, Node as TSNode


# ─────────────────────────────────────────────────────────────────────────────
# Node / Edge type enums  (mirrors CMG Instance Layer spec)
# ─────────────────────────────────────────────────────────────────────────────

class NodeType(str, Enum):
    OLT_PORT           = "OLT_PORT"
    SPLITTER           = "SPLITTER"
    FEEDER_FIBER       = "FEEDER_FIBER"
    DISTRIBUTION_FIBER = "DISTRIBUTION_FIBER"
    ONT                = "ONT"
    CUSTOMER           = "CUSTOMER"
    SERVICE_ZONE       = "SERVICE_ZONE"
    # dynamic (attached later by log streams)
    LOG_EVENT          = "LOG_EVENT"
    METRIC             = "METRIC"


class EdgeType(str, Enum):
    FEEDS_SPLITTER  = "FEEDS_SPLITTER"   # OLT_PORT   → SPLITTER
    SPLITS_TO_ONT   = "SPLITS_TO_ONT"    # SPLITTER   → ONT
    SERVES_CUSTOMER = "SERVES_CUSTOMER"  # ONT        → CUSTOMER
    CARRIED_ON      = "CARRIED_ON"       # OLT_PORT   → FEEDER_FIBER
    CONNECTS_TO     = "CONNECTS_TO"      # FEEDER_FIBER → SPLITTER
    DIST_TO_ONT     = "DIST_TO_ONT"      # SPLITTER   → ONT (dist fiber)
    IN_ZONE         = "IN_ZONE"          # SPLITTER   → SERVICE_ZONE
    # dynamic cross-layer (attached at runtime)
    ALARM_ON        = "ALARM_ON"         # LOG_EVENT  → OLT_PORT / ONT
    METRIC_OF       = "METRIC_OF"        # METRIC     → ONT


# ─────────────────────────────────────────────────────────────────────────────
# Type Layer schema  — legal (source, target) pairs per EdgeType
# ─────────────────────────────────────────────────────────────────────────────

LEGAL_EDGES: Dict[EdgeType, Tuple[Set[NodeType], Set[NodeType]]] = {
    EdgeType.FEEDS_SPLITTER:  ({NodeType.OLT_PORT},    {NodeType.SPLITTER}),
    EdgeType.SPLITS_TO_ONT:   ({NodeType.SPLITTER},    {NodeType.ONT}),
    EdgeType.SERVES_CUSTOMER: ({NodeType.ONT},         {NodeType.CUSTOMER}),
    EdgeType.CARRIED_ON:      ({NodeType.OLT_PORT},    {NodeType.FEEDER_FIBER}),
    EdgeType.CONNECTS_TO:     ({NodeType.FEEDER_FIBER},{NodeType.SPLITTER}),
    EdgeType.DIST_TO_ONT:     ({NodeType.SPLITTER},    {NodeType.ONT}),
    EdgeType.IN_ZONE:         ({NodeType.SPLITTER},    {NodeType.SERVICE_ZONE}),
    EdgeType.ALARM_ON:        ({NodeType.LOG_EVENT},   {NodeType.OLT_PORT, NodeType.ONT,
                                                         NodeType.SPLITTER, NodeType.FEEDER_FIBER}),
    EdgeType.METRIC_OF:       ({NodeType.METRIC},      {NodeType.ONT, NodeType.OLT_PORT}),
}

# λ decay rates (CMG spec §4.2)
LAMBDA: Dict[EdgeType, float] = {
    EdgeType.FEEDS_SPLITTER:  0.0005,   # permanent plant — ~23 min half-life
    EdgeType.SPLITS_TO_ONT:   0.0005,
    EdgeType.SERVES_CUSTOMER: 0.001,
    EdgeType.CARRIED_ON:      0.0005,
    EdgeType.CONNECTS_TO:     0.0005,
    EdgeType.DIST_TO_ONT:     0.0005,
    EdgeType.IN_ZONE:         0.0001,
    EdgeType.ALARM_ON:        0.005,    # ~139 s half-life
    EdgeType.METRIC_OF:       0.01,     # ~69 s half-life
}


# ─────────────────────────────────────────────────────────────────────────────
# Graph data structures
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class GraphNode:
    node_id:    str
    node_type:  NodeType
    attributes: Dict[str, Any] = field(default_factory=dict)

    def __hash__(self):  return hash(self.node_id)
    def __eq__(self, o): return isinstance(o, GraphNode) and self.node_id == o.node_id
    def __repr__(self):  return f"<{self.node_type.value} {self.node_id!r}>"


@dataclass
class GraphEdge:
    """
    Directed edge with CMG weight formula:
    W(u,v,t) = Σ co(u,v,τ) × e^(−λ × (t−τ))
    """
    src_id:     str
    tgt_id:     str
    edge_type:  EdgeType
    lambda_val: float = 0.0005
    co_events:  List[Tuple[float, int]] = field(default_factory=list)

    def weight(self, t: float | None = None) -> float:
        t = t or time.time()
        return sum(c * math.exp(-self.lambda_val * (t - tau))
                   for tau, c in self.co_events)

    def record(self, count: int = 1, tau: float | None = None) -> None:
        self.co_events.append((tau or time.time(), count))

    def __repr__(self):
        return (f"<Edge {self.src_id!r} "
                f"--[{self.edge_type.value}]--> {self.tgt_id!r} "
                f"W={self.weight():.4f}>")


class SchemaError(Exception):
    pass


class FTTHGraph:
    """
    CMG Instance Layer graph for an FTTH network.

    Built by TopologyParser from ftth_topology.py.
    Supports blast-radius queries, zone impact, and SLA-tier filtering.
    """

    def __init__(self):
        self._nodes:   Dict[str, GraphNode] = {}
        self._edges:   Dict[Tuple[str,str,EdgeType], GraphEdge] = {}
        # adjacency: src_id → list of (tgt_id, EdgeType)
        self._out:     Dict[str, List[Tuple[str, EdgeType]]] = {}
        # reverse adjacency for upstream traversal
        self._in:      Dict[str, List[Tuple[str, EdgeType]]] = {}

    # ── Mutation ───────────────────────────────────────────────────

    def add_node(self, n: GraphNode) -> GraphNode:
        self._nodes[n.node_id] = n
        self._out.setdefault(n.node_id, [])
        self._in.setdefault(n.node_id, [])
        return n

    def add_edge(self, e: GraphEdge) -> GraphEdge:
        # Type Layer constraint enforcement
        src = self._nodes.get(e.src_id)
        tgt = self._nodes.get(e.tgt_id)
        if not src:
            raise SchemaError(f"Unknown src node: {e.src_id!r}")
        if not tgt:
            raise SchemaError(f"Unknown tgt node: {e.tgt_id!r}")
        if e.edge_type in LEGAL_EDGES:
            legal_src, legal_tgt = LEGAL_EDGES[e.edge_type]
            if src.node_type not in legal_src or tgt.node_type not in legal_tgt:
                raise SchemaError(
                    f"Schema violation: {src.node_type.value} "
                    f"--[{e.edge_type.value}]--> {tgt.node_type.value} is not legal."
                )
        key = (e.src_id, e.tgt_id, e.edge_type)
        if key not in self._edges:
            self._edges[key] = e
            self._out[e.src_id].append((e.tgt_id, e.edge_type))
            self._in[e.tgt_id].append((e.src_id, e.edge_type))
        return self._edges[key]

    # ── Lookup ─────────────────────────────────────────────────────

    def node(self, node_id: str) -> Optional[GraphNode]:
        return self._nodes.get(node_id)

    def nodes_of_type(self, nt: NodeType) -> List[GraphNode]:
        return [n for n in self._nodes.values() if n.node_type == nt]

    def edges_from(self, node_id: str,
                   edge_type: EdgeType | None = None) -> List[GraphEdge]:
        return [
            self._edges[(node_id, tgt, et)]
            for tgt, et in self._out.get(node_id, [])
            if edge_type is None or et == edge_type
        ]

    def neighbors(self, node_id: str,
                  edge_type: EdgeType | None = None) -> List[GraphNode]:
        return [
            self._nodes[tgt]
            for tgt, et in self._out.get(node_id, [])
            if (edge_type is None or et == edge_type) and tgt in self._nodes
        ]

    # ── CMG queries ────────────────────────────────────────────────

    def blast_radius(self, node_id: str) -> Dict[str, Any]:
        """
        Compute the full blast radius of a failure starting at node_id.
        Traverses: OLT_PORT → SPLITTER → ONT → CUSTOMER
        Returns counts, SLA breakdown, and affected zone list.
        """
        if node_id not in self._nodes:
            return {"error": f"Node {node_id!r} not found"}

        visited:   Set[str] = set()
        customers: List[GraphNode] = []
        splitters: List[GraphNode] = []
        onts:      List[GraphNode] = []
        zones:     Set[str] = set()

        queue = [node_id]
        while queue:
            nid = queue.pop(0)
            if nid in visited:
                continue
            visited.add(nid)
            n = self._nodes[nid]

            if n.node_type == NodeType.CUSTOMER:
                customers.append(n)
                continue
            if n.node_type == NodeType.SPLITTER:
                splitters.append(n)
            if n.node_type == NodeType.ONT:
                onts.append(n)

            for tgt, et in self._out.get(nid, []):
                if et in (EdgeType.FEEDS_SPLITTER, EdgeType.SPLITS_TO_ONT,
                          EdgeType.SERVES_CUSTOMER, EdgeType.CONNECTS_TO,
                          EdgeType.IN_ZONE):
                    if tgt not in visited:
                        queue.append(tgt)
                if et == EdgeType.IN_ZONE:
                    zone_node = self._nodes.get(tgt)
                    if zone_node:
                        zones.add(zone_node.node_id)

        # SLA breakdown
        sla_counts: Dict[str, int] = {}
        for cx in customers:
            tier = cx.attributes.get("sla_tier", "unknown")
            sla_counts[tier] = sla_counts.get(tier, 0) + 1

        return {
            "root":            node_id,
            "total_customers": len(customers),
            "customers":       [c.node_id for c in customers],
            "splitters":       [s.node_id for s in splitters],
            "onts":            [o.node_id for o in onts],
            "zones_affected":  sorted(zones),
            "sla_breakdown":   sla_counts,
        }

    def upstream_path(self, node_id: str) -> List[List[str]]:
        """
        Walk upstream from a node back to OLT ports.
        Returns all paths as lists of node IDs.
        """
        paths: List[List[str]] = []

        def _dfs(nid: str, path: List[str], visited: Set[str]):
            if nid in visited:
                return
            visited = visited | {nid}
            path = path + [nid]
            n = self._nodes.get(nid)
            if not n:
                return
            if n.node_type == NodeType.OLT_PORT:
                paths.append(path)
                return
            parents = self._in.get(nid, [])
            if not parents:
                paths.append(path)
                return
            for parent_id, et in parents:
                _dfs(parent_id, path, visited)

        _dfs(node_id, [], set())
        return paths

    # ── Summary ────────────────────────────────────────────────────

    def summary(self) -> str:
        type_counts: Dict[str, int] = {}
        for n in self._nodes.values():
            type_counts[n.node_type.value] = type_counts.get(n.node_type.value, 0) + 1
        edge_counts: Dict[str, int] = {}
        for e in self._edges.values():
            edge_counts[e.edge_type.value] = edge_counts.get(e.edge_type.value, 0) + 1

        lines = [
            "═" * 55,
            "  FTTH CMG Graph — Static Skeleton Summary",
            "═" * 55,
            f"  Total nodes : {len(self._nodes)}",
            f"  Total edges : {len(self._edges)}",
            "",
            "  Node types:",
        ]
        for nt, count in sorted(type_counts.items()):
            lines.append(f"    {nt:<22} {count:>4}")
        lines += ["", "  Edge types:"]
        for et, count in sorted(edge_counts.items()):
            lines.append(f"    {et:<22} {count:>4}")
        lines.append("═" * 55)
        return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# TopologyParser  — the tree-sitter AST reader
# ─────────────────────────────────────────────────────────────────────────────

class TopologyParser:
    """
    Reads ftth_topology.py with tree-sitter and populates an FTTHGraph.

    Does NOT import or exec the topology file — reads it purely as bytes
    and extracts node / edge declarations from the AST.
    """

    # Map the string type name in @node(type="...") to NodeType enum
    _NODE_TYPE_MAP: Dict[str, NodeType] = {nt.value: nt for nt in NodeType}
    _EDGE_TYPE_MAP: Dict[str, EdgeType] = {et.value: et for et in EdgeType}

    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self._lang = Language(tspython.language())
        self._parser = Parser(self._lang)

    # ── Public API ────────────────────────────────────────────────

    @classmethod
    def load(cls, filepath: str | Path,
             verbose: bool = False) -> FTTHGraph:
        """Parse ftth_topology.py and return a populated FTTHGraph."""
        p = cls(verbose=verbose)
        return p._parse(Path(filepath))

    # ── Internal ──────────────────────────────────────────────────

    def _parse(self, path: Path) -> FTTHGraph:
        source = path.read_bytes()
        tree = self._parser.parse(source)
        graph = FTTHGraph()

        node_count = 0
        edge_count = 0
        schema_errors = 0

        for ts_node in tree.root_node.children:

            # ── Pattern A: @node(...) decorated function ──────────
            if ts_node.type == "decorated_definition":
                gn = self._extract_node_declaration(ts_node)
                if gn:
                    graph.add_node(gn)
                    node_count += 1
                    if self.verbose:
                        print(f"  [node] {gn}")

            # ── Pattern B: edge(...) call at module level ─────────
            elif ts_node.type == "expression_statement":
                call = ts_node.children[0] if ts_node.children else None
                if call and call.type == "call":
                    fn_id = call.child_by_field_name("function")
                    if fn_id and fn_id.text == b"edge":
                        ge = self._extract_edge_declaration(call, graph)
                        if ge:
                            try:
                                graph.add_edge(ge)
                                edge_count += 1
                                if self.verbose:
                                    print(f"  [edge] {ge}")
                            except SchemaError as exc:
                                schema_errors += 1
                                print(f"  [SCHEMA ERROR] {exc}", file=sys.stderr)

        print(f"\n[TopologyParser] Parsed {path.name}: "
              f"{node_count} nodes, {edge_count} edges "
              f"({schema_errors} schema errors)\n")
        return graph

    # ── Node extractor ────────────────────────────────────────────

    def _extract_node_declaration(self,
                                   dec_def: TSNode) -> Optional[GraphNode]:
        """
        decorated_definition
          decorator → call → argument_list → keyword_arguments
          function_definition → identifier (= node_id)
        """
        decorator  = None
        func_def   = None

        for child in dec_def.children:
            if child.type == "decorator":
                decorator = child
            elif child.type == "function_definition":
                func_def = child

        if not decorator or not func_def:
            return None

        # Extract decorator call arguments
        call_node = self._find_first(decorator, "call")
        if not call_node:
            return None
        fn_name_node = call_node.child_by_field_name("function")
        if not fn_name_node or fn_name_node.text != b"node":
            return None

        kwargs = self._parse_kwargs(call_node)
        type_str = kwargs.get("type", "")
        node_type = self._NODE_TYPE_MAP.get(type_str)
        if not node_type:
            print(f"  [WARN] Unknown node type {type_str!r} — skipped",
                  file=sys.stderr)
            return None

        # Node ID = function name
        name_node = func_def.child_by_field_name("name")
        if not name_node:
            return None
        node_id = name_node.text.decode("utf-8", errors="replace")

        # Docstring → description attribute
        description = self._extract_docstring(func_def)

        attrs = {k: v for k, v in kwargs.items() if k != "type"}
        if description:
            attrs["description"] = description

        return GraphNode(node_id=node_id, node_type=node_type, attributes=attrs)

    # ── Edge extractor ────────────────────────────────────────────

    def _extract_edge_declaration(self, call: TSNode,
                                   graph: FTTHGraph) -> Optional[GraphEdge]:
        """
        call
          identifier: "edge"
          argument_list
            identifier: <src_id>
            identifier: <tgt_id>
            keyword_argument: type=<EdgeType>
        """
        arg_list = call.child_by_field_name("arguments")
        if not arg_list:
            return None

        positional: List[str] = []
        kwargs: Dict[str, str] = {}

        for child in arg_list.named_children:
            if child.type == "identifier":
                positional.append(child.text.decode("utf-8", errors="replace"))
            elif child.type == "keyword_argument":
                k, v = self._parse_single_kwarg(child)
                if k:
                    kwargs[k] = v

        if len(positional) < 2:
            return None

        src_id   = positional[0]
        tgt_id   = positional[1]
        type_str = kwargs.get("type", "")

        edge_type = self._EDGE_TYPE_MAP.get(type_str)
        if not edge_type:
            print(f"  [WARN] Unknown edge type {type_str!r} — skipped",
                  file=sys.stderr)
            return None

        lam = LAMBDA.get(edge_type, 0.0005)
        ge = GraphEdge(src_id=src_id, tgt_id=tgt_id,
                       edge_type=edge_type, lambda_val=lam)
        # Seed with one co-occurrence at parse time (baseline weight > 0)
        ge.record(count=1, tau=time.time())
        return ge

    # ── AST utilities ─────────────────────────────────────────────

    def _parse_kwargs(self, call: TSNode) -> Dict[str, str]:
        """Extract all keyword arguments from a call node."""
        result: Dict[str, str] = {}
        arg_list = call.child_by_field_name("arguments")
        if not arg_list:
            return result
        for child in arg_list.named_children:
            if child.type == "keyword_argument":
                k, v = self._parse_single_kwarg(child)
                if k:
                    result[k] = v
        return result

    @staticmethod
    def _parse_single_kwarg(kw: TSNode) -> Tuple[Optional[str], str]:
        """Return (key, value) from a keyword_argument node."""
        key_node = kw.child_by_field_name("name")
        val_node = kw.child_by_field_name("value")
        if not key_node or not val_node:
            return None, ""
        key = key_node.text.decode("utf-8", errors="replace")
        # Strip surrounding quotes from string literals
        raw = val_node.text.decode("utf-8", errors="replace")
        if (raw.startswith('"') and raw.endswith('"')) or \
           (raw.startswith("'") and raw.endswith("'")):
            raw = raw[1:-1]
        return key, raw

    @staticmethod
    def _find_first(root: TSNode, node_type: str) -> Optional[TSNode]:
        """BFS to find the first descendant of a given type."""
        queue = list(root.children)
        while queue:
            n = queue.pop(0)
            if n.type == node_type:
                return n
            queue.extend(n.children)
        return None

    @staticmethod
    def _extract_docstring(func_def: TSNode) -> str:
        """Extract the first string literal in a function body as docstring."""
        body = func_def.child_by_field_name("body")
        if not body:
            return ""
        for child in body.children:
            if child.type == "expression_statement":
                for sub in child.children:
                    if sub.type == "string":
                        raw = sub.text.decode("utf-8", errors="replace")
                        return raw.strip("\"'").strip()
        return ""


# ─────────────────────────────────────────────────────────────────────────────
# CLI entry point
# ─────────────────────────────────────────────────────────────────────────────

def main():
    import json

    topology_file = sys.argv[1] if len(sys.argv) > 1 else "ftth_topology.py"
    verbose = "--verbose" in sys.argv or "-v" in sys.argv

    print(f"\n[ftth-cmg] Loading topology from: {topology_file}")
    graph = TopologyParser.load(topology_file, verbose=verbose)
    print(graph.summary())

    # ── Example queries ──────────────────────────────────────────

    print("\n── Blast Radius Query: OLT_7_P4 fails ──")
    br = graph.blast_radius("OLT_7_P4")
    print(f"  Customers affected : {br['total_customers']}")
    print(f"  Splitters down     : {br['splitters']}")
    print(f"  ONTs offline       : {len(br['onts'])}")
    print(f"  Zones affected     : {br['zones_affected']}")
    print(f"  SLA breakdown      : {br['sla_breakdown']}")

    print("\n── Blast Radius Query: FEEDER_F22 cut ──")
    br2 = graph.blast_radius("FEEDER_F22")
    print(f"  Customers affected : {br2['total_customers']}")
    print(f"  Zones affected     : {br2['zones_affected']}")
    print(f"  SLA breakdown      : {br2['sla_breakdown']}")

    print("\n── Upstream path from ONT_N03 ──")
    paths = graph.upstream_path("ONT_N03")
    for path in paths:
        print("  " + " → ".join(path))

    print("\n── All enterprise / business customers ──")
    for cx in graph.nodes_of_type(NodeType.CUSTOMER):
        tier = cx.attributes.get("sla_tier", "")
        if tier in ("enterprise", "business"):
            print(f"  {cx.node_id}  tier={tier}  "
                  f"services={cx.attributes.get('services', '')}")

    print("\n── Edge weights (W at t=now, λ decay active) ──")
    for e in list(graph._edges.values())[:8]:
        print(f"  {e}")

    # JSON export
    if "--json" in sys.argv:
        out = {
            "nodes": [
                {"id": n.node_id, "type": n.node_type.value, **n.attributes}
                for n in graph._nodes.values()
            ],
            "edges": [
                {"src": e.src_id, "tgt": e.tgt_id,
                 "type": e.edge_type.value, "weight": e.weight()}
                for e in graph._edges.values()
            ],
        }
        print("\n── JSON export ──")
        print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
