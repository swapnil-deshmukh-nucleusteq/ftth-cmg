# ftth-cmg — FTTH Network Topology as Code

A two-file system for declaring and parsing FTTH network topology
into a CMG-compatible static graph.

## How it works

```
ftth_topology.py          ← check this in. edit to model your network.
topology_parser.py        ← check this in. never needs editing.
```

`ftth_topology.py` is **both** valid Python and the machine-readable
network schema. Tree-sitter reads its AST — no exec, no import,
no eval — and produces a typed, weighted graph of every node and edge
in your FTTH plant.

```
@node(type="OLT_PORT", vendor="Nokia", co="CO-MAIN")
def OLT_7_P4():
    """OLT chassis 7, port 4. Primary North zone feeder."""

@node(type="SPLITTER", split_ratio="1:8", zone="ZONE_NORTH")
def S14():
    """Splitter 14, cabinet CAB-N3."""

edge(OLT_7_P4, S14, type="FEEDS_SPLITTER")
```

The `@node(...)` decorator above a `def` declares a CMG node.
The `edge(src, tgt, type=...)` call declares a directed typed edge.
The `def` body is human documentation — the parser reads it as
the node description attribute.

## Quick start

```bash
pip install tree-sitter tree-sitter-python networkx

# Parse the topology and run example queries
python topology_parser.py ftth_topology.py

# With verbose AST output
python topology_parser.py ftth_topology.py --verbose

# Export to JSON
python topology_parser.py ftth_topology.py --json > graph.json
```

## Node types

| Type | What it represents | Source |
|---|---|---|
| `OLT_PORT` | OLT chassis + port | NMS inventory |
| `SPLITTER` | Passive 1:8 or 1:16 splitter | OSP GIS records |
| `FEEDER_FIBER` | Feeder cable from CO to distribution | OSP GIS records |
| `DISTRIBUTION_FIBER` | Drop fiber from splitter to ONT | OSP GIS records |
| `ONT` | Customer premises optical terminal | Provisioning DB |
| `CUSTOMER` | Subscriber account with SLA tier | BSS / CRM |
| `SERVICE_ZONE` | Logical geographic zone | OSS config |
| `LOG_EVENT` | SNMP alarm / syslog (attached at runtime) | Log stream |
| `METRIC` | ONT power level / OLT utilization (runtime) | Telemetry |

## Edge types and Type Layer schema

| Edge | Source → Target | λ decay |
|---|---|---|
| `FEEDS_SPLITTER` | OLT_PORT → SPLITTER | 0.0005 |
| `SPLITS_TO_ONT` | SPLITTER → ONT | 0.0005 |
| `SERVES_CUSTOMER` | ONT → CUSTOMER | 0.001 |
| `CARRIED_ON` | OLT_PORT → FEEDER_FIBER | 0.0005 |
| `CONNECTS_TO` | FEEDER_FIBER → SPLITTER | 0.0005 |
| `IN_ZONE` | SPLITTER → SERVICE_ZONE | 0.0001 |
| `ALARM_ON` | LOG_EVENT → OLT_PORT / ONT | 0.005 |
| `METRIC_OF` | METRIC → ONT / OLT_PORT | 0.01 |

Invalid edges (e.g. OLT_PORT directly to CUSTOMER) are rejected
with a `SchemaError` at parse time — impossible to create by construction.

## Blast radius query

```python
from topology_parser import TopologyParser

graph = TopologyParser.load("ftth_topology.py")

result = graph.blast_radius("OLT_7_P4")
# {
#   'root': 'OLT_7_P4',
#   'total_customers': 12,
#   'splitters': ['S14', 'S15'],
#   'onts': [...],
#   'zones_affected': ['ZONE_NORTH'],
#   'sla_breakdown': {'standard': 10, 'premium': 2}
# }
```

## Upstream path query

```python
paths = graph.upstream_path("ONT_N03")
# [['ONT_N03', 'S14', 'FEEDER_F22', 'OLT_7_P4'],
#  ['ONT_N03', 'S14', 'OLT_7_P4']]
```

## CMG edge weight formula

Every edge carries the CMG Instance Layer weight:

```
W(u,v,t) = Σ co(u,v,τ) × e^(−λ × (t−τ))
```

Static topology edges are seeded with one co-occurrence at parse time
(W ≈ 1.0 immediately after load, then decay begins).
Live log events and telemetry attach additional co-occurrences at runtime,
raising weights on active causal paths.

## Adding nodes and edges

Edit `ftth_topology.py` only. The parser reads whatever is in the file.

```python
# Add a new OLT port
@node(type="OLT_PORT", vendor="Calix", co="CO-WEST", capacity_gb=10.0)
def OLT_9_P1():
    """New West CO port serving expansion area."""

# Add a new splitter
@node(type="SPLITTER", split_ratio="1:8", zone="ZONE_WEST")
def S40():
    """Splitter 40, West expansion cabinet."""

# Wire them up
edge(OLT_9_P1, S40, type="FEEDS_SPLITTER")
```

Commit the file. The parser produces the updated graph on next run.

## Files

```
ftth_topology.py     Network declaration — edit this to model your plant
topology_parser.py   Tree-sitter parser + FTTHGraph + CLI — never edit
README.md            This file
```
