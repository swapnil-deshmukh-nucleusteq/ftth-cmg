"""
ftth_topology.py
================
FTTH Network Topology Declaration
----------------------------------
This file IS the network topology.

It is valid Python and also the input to the tree-sitter parser.
When the parser reads this file it produces the full CMG Instance Layer
graph: every node, every edge, every physical relationship.

Rules
-----
- Declare nodes with @node(...) above a def statement.
  The def name becomes the node identifier used in edge() calls.
- Declare edges with edge(src, tgt, type=...) at module level.
- The decorator and edge() calls are the machine-readable schema.
  The def body is human documentation — it is ignored by the parser.
- To add a new node: add a @node(...) def block.
- To add a new link: add an edge() call in the EDGES section.
- Nothing else in this file should be edited.

Node types
----------
  OLT_PORT | SPLITTER | FEEDER_FIBER | DISTRIBUTION_FIBER
  ONT | CUSTOMER | SERVICE_ZONE

Edge types
----------
  FEEDS_SPLITTER   OLT_PORT     → SPLITTER
  SPLITS_TO_ONT    SPLITTER     → ONT
  SERVES_CUSTOMER  ONT          → CUSTOMER
  CARRIED_ON       OLT_PORT     → FEEDER_FIBER
  CONNECTS_TO      FEEDER_FIBER → SPLITTER
  DIST_TO_ONT      SPLITTER     → ONT  (distribution fiber hop)
  IN_ZONE          SPLITTER     → SERVICE_ZONE
"""

# ─── runtime stubs ────────────────────────────────────────────────────────────
# These are real Python callables so the file runs without error.
# The tree-sitter parser reads ONLY the decorators and edge() calls;
# the runtime stubs are used when you import and run the file directly.

_REGISTRY = {}   # node_id → metadata dict


def node(
    type: str,
    *,
    vendor: str = "",
    zone: str = "",
    co: str = "",
    split_ratio: str = "",
    sla_tier: str = "",
    services: str = "",
    length_m: float = 0.0,
    model: str = "",
    region: str = "",
    capacity_gb: float = 0.0,
):
    """
    Decorator that registers a node declaration.
    The decorated function name becomes the node identifier.
    """
    def _decorator(fn):
        _REGISTRY[fn.__name__] = {
            "node_id":    fn.__name__,
            "node_type":  type,
            "vendor":     vendor,
            "zone":       zone,
            "co":         co,
            "split_ratio":split_ratio,
            "sla_tier":   sla_tier,
            "services":   services,
            "length_m":   length_m,
            "model":      model,
            "region":     region,
            "capacity_gb":capacity_gb,
            "doc":        (fn.__doc__ or "").strip(),
        }
        return fn
    return _decorator


_EDGES = []   # list of edge dicts


def edge(src, tgt, *, type: str):
    """
    Declare a directed edge between two nodes.
    src / tgt are the decorated-function objects (not strings).
    """
    src_id = src.__name__ if callable(src) else str(src)
    tgt_id = tgt.__name__ if callable(tgt) else str(tgt)
    _EDGES.append({"src": src_id, "tgt": tgt_id, "edge_type": type})


# ═════════════════════════════════════════════════════════════════════════════
# SERVICE ZONES
# ═════════════════════════════════════════════════════════════════════════════

@node(type="SERVICE_ZONE", region="North")
def ZONE_NORTH():
    """Northern distribution zone. Covers streets N1–N22."""


@node(type="SERVICE_ZONE", region="South")
def ZONE_SOUTH():
    """Southern distribution zone. Covers streets S1–S18."""


@node(type="SERVICE_ZONE", region="East")
def ZONE_EAST():
    """Eastern distribution zone. Covers the industrial estate."""


# ═════════════════════════════════════════════════════════════════════════════
# CENTRAL OFFICE — OLT CHASSIS
# ═════════════════════════════════════════════════════════════════════════════

@node(type="OLT_PORT", vendor="Nokia", co="CO-MAIN", capacity_gb=10.0)
def OLT_7_P4():
    """
    OLT chassis 7, port 4.
    Primary feeder for the North zone splitter cluster.
    Rated 10 Gbps downstream.
    """


@node(type="OLT_PORT", vendor="Nokia", co="CO-MAIN", capacity_gb=10.0)
def OLT_7_P5():
    """
    OLT chassis 7, port 5.
    Primary feeder for the South zone splitter cluster.
    """


@node(type="OLT_PORT", vendor="Calix", co="CO-EAST", capacity_gb=10.0)
def OLT_3_P2():
    """
    OLT chassis 3, port 2 at the East CO.
    Serves the industrial estate zone.
    """


# ═════════════════════════════════════════════════════════════════════════════
# FEEDER FIBER
# ═════════════════════════════════════════════════════════════════════════════

@node(type="FEEDER_FIBER", length_m=1200.0, co="CO-MAIN")
def FEEDER_F22():
    """
    Feeder cable F22 from CO-MAIN to the North distribution cabinet.
    12-strand single-mode OS2. Installed 2019.
    """


@node(type="FEEDER_FIBER", length_m=980.0, co="CO-MAIN")
def FEEDER_F23():
    """
    Feeder cable F23 from CO-MAIN to the South distribution cabinet.
    12-strand single-mode OS2.
    """


@node(type="FEEDER_FIBER", length_m=3400.0, co="CO-EAST")
def FEEDER_F07():
    """
    Long-haul feeder F07 from CO-EAST to the East industrial estate.
    24-strand OS2. Buried duct.
    """


# ═════════════════════════════════════════════════════════════════════════════
# DISTRIBUTION SPLITTERS  (1:8 passive)
# ═════════════════════════════════════════════════════════════════════════════

@node(type="SPLITTER", split_ratio="1:8", zone="ZONE_NORTH")
def S14():
    """
    Splitter 14 — North zone, cabinet CAB-N3.
    Serves ONT legs N01–N08.
    """


@node(type="SPLITTER", split_ratio="1:8", zone="ZONE_NORTH")
def S15():
    """
    Splitter 15 — North zone, cabinet CAB-N4.
    Serves ONT legs N09–N16.
    """


@node(type="SPLITTER", split_ratio="1:8", zone="ZONE_SOUTH")
def S22():
    """
    Splitter 22 — South zone, cabinet CAB-S1.
    Serves ONT legs S01–S08.
    """


@node(type="SPLITTER", split_ratio="1:8", zone="ZONE_SOUTH")
def S23():
    """
    Splitter 23 — South zone, cabinet CAB-S2.
    Serves ONT legs S09–S16.
    """


@node(type="SPLITTER", split_ratio="1:8", zone="ZONE_EAST")
def S31():
    """
    Splitter 31 — East industrial zone.
    Serves business ONT legs E01–E08.
    """


# ═════════════════════════════════════════════════════════════════════════════
# ONTs  (Optical Network Terminals at customer premises)
# ═════════════════════════════════════════════════════════════════════════════

# ── North zone — S14 ─────────────────────────────────────────────────────────

@node(type="ONT", model="Nokia G-010G-A", zone="ZONE_NORTH")
def ONT_N01():
    """12 Maple Street. Residential."""

@node(type="ONT", model="Nokia G-010G-A", zone="ZONE_NORTH")
def ONT_N02():
    """14 Maple Street. Residential."""

@node(type="ONT", model="Nokia G-010G-A", zone="ZONE_NORTH")
def ONT_N03():
    """16 Maple Street. Residential."""

@node(type="ONT", model="Nokia G-010G-A", zone="ZONE_NORTH")
def ONT_N04():
    """18 Maple Street. Residential."""

@node(type="ONT", model="Nokia G-010G-A", zone="ZONE_NORTH")
def ONT_N05():
    """20 Maple Street. Residential."""

@node(type="ONT", model="Nokia G-010G-A", zone="ZONE_NORTH")
def ONT_N06():
    """22 Maple Street. Residential."""

@node(type="ONT", model="Nokia G-010G-A", zone="ZONE_NORTH")
def ONT_N07():
    """24 Maple Street. Residential."""

@node(type="ONT", model="Nokia G-010G-A", zone="ZONE_NORTH")
def ONT_N08():
    """26 Maple Street. Residential."""

# ── North zone — S15 ─────────────────────────────────────────────────────────

@node(type="ONT", model="Nokia G-010G-A", zone="ZONE_NORTH")
def ONT_N09():
    """1 Oak Avenue. Residential."""

@node(type="ONT", model="Nokia G-010G-A", zone="ZONE_NORTH")
def ONT_N10():
    """3 Oak Avenue. Residential."""

@node(type="ONT", model="Nokia G-010G-A", zone="ZONE_NORTH")
def ONT_N11():
    """5 Oak Avenue. Residential."""

@node(type="ONT", model="Nokia G-010G-A", zone="ZONE_NORTH")
def ONT_N12():
    """7 Oak Avenue. Residential."""

# ── South zone — S22 ─────────────────────────────────────────────────────────

@node(type="ONT", model="Calix 716GE-I", zone="ZONE_SOUTH")
def ONT_S01():
    """4 River Road. Residential."""

@node(type="ONT", model="Calix 716GE-I", zone="ZONE_SOUTH")
def ONT_S02():
    """6 River Road. Residential."""

@node(type="ONT", model="Calix 716GE-I", zone="ZONE_SOUTH")
def ONT_S03():
    """8 River Road. Residential."""

@node(type="ONT", model="Calix 716GE-I", zone="ZONE_SOUTH")
def ONT_S04():
    """10 River Road. Residential."""

# ── South zone — S23 ─────────────────────────────────────────────────────────

@node(type="ONT", model="Calix 716GE-I", zone="ZONE_SOUTH")
def ONT_S05():
    """2 Elm Close. Residential."""

@node(type="ONT", model="Calix 716GE-I", zone="ZONE_SOUTH")
def ONT_S06():
    """4 Elm Close. Residential."""

@node(type="ONT", model="Calix 716GE-I", zone="ZONE_SOUTH")
def ONT_S07():
    """6 Elm Close. Residential."""

@node(type="ONT", model="Calix 716GE-I", zone="ZONE_SOUTH")
def ONT_S08():
    """8 Elm Close. Residential."""

# ── East zone — S31 (business customers, higher SLA) ─────────────────────────

@node(type="ONT", model="Huawei EG8145X6", zone="ZONE_EAST")
def ONT_E01():
    """Unit 1, East Industrial Estate. SMB."""

@node(type="ONT", model="Huawei EG8145X6", zone="ZONE_EAST")
def ONT_E02():
    """Unit 2, East Industrial Estate. SMB."""

@node(type="ONT", model="Huawei EG8145X6", zone="ZONE_EAST")
def ONT_E03():
    """Unit 3, East Industrial Estate. Enterprise."""

@node(type="ONT", model="Huawei EG8145X6", zone="ZONE_EAST")
def ONT_E04():
    """Unit 4, East Industrial Estate. Enterprise."""


# ═════════════════════════════════════════════════════════════════════════════
# CUSTOMERS
# ═════════════════════════════════════════════════════════════════════════════

# ── North residential ─────────────────────────────────────────────────────────

@node(type="CUSTOMER", sla_tier="standard", services="internet,voip")
def CX_1001():
    """Account 1001. 12 Maple Street."""

@node(type="CUSTOMER", sla_tier="standard", services="internet,voip")
def CX_1002():
    """Account 1002. 14 Maple Street."""

@node(type="CUSTOMER", sla_tier="standard", services="internet,voip,iptv")
def CX_1003():
    """Account 1003. 16 Maple Street."""

@node(type="CUSTOMER", sla_tier="standard", services="internet")
def CX_1004():
    """Account 1004. 18 Maple Street."""

@node(type="CUSTOMER", sla_tier="standard", services="internet,voip")
def CX_1005():
    """Account 1005. 20 Maple Street."""

@node(type="CUSTOMER", sla_tier="standard", services="internet,voip")
def CX_1006():
    """Account 1006. 22 Maple Street."""

@node(type="CUSTOMER", sla_tier="premium", services="internet,voip,iptv")
def CX_1007():
    """Account 1007. 24 Maple Street. Premium tier."""

@node(type="CUSTOMER", sla_tier="standard", services="internet")
def CX_1008():
    """Account 1008. 26 Maple Street."""

@node(type="CUSTOMER", sla_tier="standard", services="internet,voip")
def CX_1009():
    """Account 1009. 1 Oak Avenue."""

@node(type="CUSTOMER", sla_tier="standard", services="internet,voip")
def CX_1010():
    """Account 1010. 3 Oak Avenue."""

@node(type="CUSTOMER", sla_tier="premium", services="internet,voip,iptv")
def CX_1011():
    """Account 1011. 5 Oak Avenue. Premium tier."""

@node(type="CUSTOMER", sla_tier="standard", services="internet")
def CX_1012():
    """Account 1012. 7 Oak Avenue."""

# ── South residential ─────────────────────────────────────────────────────────

@node(type="CUSTOMER", sla_tier="standard", services="internet,voip")
def CX_2001():
    """Account 2001. 4 River Road."""

@node(type="CUSTOMER", sla_tier="standard", services="internet")
def CX_2002():
    """Account 2002. 6 River Road."""

@node(type="CUSTOMER", sla_tier="standard", services="internet,voip,iptv")
def CX_2003():
    """Account 2003. 8 River Road."""

@node(type="CUSTOMER", sla_tier="premium", services="internet,voip,iptv")
def CX_2004():
    """Account 2004. 10 River Road. Premium tier."""

@node(type="CUSTOMER", sla_tier="standard", services="internet,voip")
def CX_2005():
    """Account 2005. 2 Elm Close."""

@node(type="CUSTOMER", sla_tier="standard", services="internet")
def CX_2006():
    """Account 2006. 4 Elm Close."""

@node(type="CUSTOMER", sla_tier="standard", services="internet,voip")
def CX_2007():
    """Account 2007. 6 Elm Close."""

@node(type="CUSTOMER", sla_tier="standard", services="internet")
def CX_2008():
    """Account 2008. 8 Elm Close."""

# ── East business ─────────────────────────────────────────────────────────────

@node(type="CUSTOMER", sla_tier="business", services="internet,voip,leased_line")
def CX_3001():
    """Account 3001. Unit 1 East Industrial. Business SLA."""

@node(type="CUSTOMER", sla_tier="business", services="internet,voip")
def CX_3002():
    """Account 3002. Unit 2 East Industrial. Business SLA."""

@node(type="CUSTOMER", sla_tier="enterprise", services="internet,voip,leased_line,mpls")
def CX_3003():
    """Account 3003. Unit 3 East Industrial. Enterprise SLA — 4hr RTO."""

@node(type="CUSTOMER", sla_tier="enterprise", services="internet,voip,leased_line,mpls")
def CX_3004():
    """Account 3004. Unit 4 East Industrial. Enterprise SLA — 4hr RTO."""


# ═════════════════════════════════════════════════════════════════════════════
# EDGES  —  physical topology relationships
# Every edge() call here becomes a typed, weighted CMG Instance Layer edge.
# ═════════════════════════════════════════════════════════════════════════════

# ── OLT ports → feeder fiber (CARRIED_ON) ────────────────────────────────────

edge(OLT_7_P4, FEEDER_F22, type="CARRIED_ON")
edge(OLT_7_P5, FEEDER_F23, type="CARRIED_ON")
edge(OLT_3_P2, FEEDER_F07, type="CARRIED_ON")

# ── Feeder fiber → splitters (CONNECTS_TO) ───────────────────────────────────

edge(FEEDER_F22, S14, type="CONNECTS_TO")
edge(FEEDER_F22, S15, type="CONNECTS_TO")
edge(FEEDER_F23, S22, type="CONNECTS_TO")
edge(FEEDER_F23, S23, type="CONNECTS_TO")
edge(FEEDER_F07, S31, type="CONNECTS_TO")

# ── OLT ports → splitters (FEEDS_SPLITTER — PON signal path) ─────────────────

edge(OLT_7_P4, S14, type="FEEDS_SPLITTER")
edge(OLT_7_P4, S15, type="FEEDS_SPLITTER")
edge(OLT_7_P5, S22, type="FEEDS_SPLITTER")
edge(OLT_7_P5, S23, type="FEEDS_SPLITTER")
edge(OLT_3_P2, S31, type="FEEDS_SPLITTER")

# ── Splitters → ONTs (SPLITS_TO_ONT) ─────────────────────────────────────────

edge(S14, ONT_N01, type="SPLITS_TO_ONT")
edge(S14, ONT_N02, type="SPLITS_TO_ONT")
edge(S14, ONT_N03, type="SPLITS_TO_ONT")
edge(S14, ONT_N04, type="SPLITS_TO_ONT")
edge(S14, ONT_N05, type="SPLITS_TO_ONT")
edge(S14, ONT_N06, type="SPLITS_TO_ONT")
edge(S14, ONT_N07, type="SPLITS_TO_ONT")
edge(S14, ONT_N08, type="SPLITS_TO_ONT")

edge(S15, ONT_N09, type="SPLITS_TO_ONT")
edge(S15, ONT_N10, type="SPLITS_TO_ONT")
edge(S15, ONT_N11, type="SPLITS_TO_ONT")
edge(S15, ONT_N12, type="SPLITS_TO_ONT")

edge(S22, ONT_S01, type="SPLITS_TO_ONT")
edge(S22, ONT_S02, type="SPLITS_TO_ONT")
edge(S22, ONT_S03, type="SPLITS_TO_ONT")
edge(S22, ONT_S04, type="SPLITS_TO_ONT")

edge(S23, ONT_S05, type="SPLITS_TO_ONT")
edge(S23, ONT_S06, type="SPLITS_TO_ONT")
edge(S23, ONT_S07, type="SPLITS_TO_ONT")
edge(S23, ONT_S08, type="SPLITS_TO_ONT")

edge(S31, ONT_E01, type="SPLITS_TO_ONT")
edge(S31, ONT_E02, type="SPLITS_TO_ONT")
edge(S31, ONT_E03, type="SPLITS_TO_ONT")
edge(S31, ONT_E04, type="SPLITS_TO_ONT")

# ── ONTs → customers (SERVES_CUSTOMER) ───────────────────────────────────────

edge(ONT_N01, CX_1001, type="SERVES_CUSTOMER")
edge(ONT_N02, CX_1002, type="SERVES_CUSTOMER")
edge(ONT_N03, CX_1003, type="SERVES_CUSTOMER")
edge(ONT_N04, CX_1004, type="SERVES_CUSTOMER")
edge(ONT_N05, CX_1005, type="SERVES_CUSTOMER")
edge(ONT_N06, CX_1006, type="SERVES_CUSTOMER")
edge(ONT_N07, CX_1007, type="SERVES_CUSTOMER")
edge(ONT_N08, CX_1008, type="SERVES_CUSTOMER")

edge(ONT_N09, CX_1009, type="SERVES_CUSTOMER")
edge(ONT_N10, CX_1010, type="SERVES_CUSTOMER")
edge(ONT_N11, CX_1011, type="SERVES_CUSTOMER")
edge(ONT_N12, CX_1012, type="SERVES_CUSTOMER")

edge(ONT_S01, CX_2001, type="SERVES_CUSTOMER")
edge(ONT_S02, CX_2002, type="SERVES_CUSTOMER")
edge(ONT_S03, CX_2003, type="SERVES_CUSTOMER")
edge(ONT_S04, CX_2004, type="SERVES_CUSTOMER")

edge(ONT_S05, CX_2005, type="SERVES_CUSTOMER")
edge(ONT_S06, CX_2006, type="SERVES_CUSTOMER")
edge(ONT_S07, CX_2007, type="SERVES_CUSTOMER")
edge(ONT_S08, CX_2008, type="SERVES_CUSTOMER")

edge(ONT_E01, CX_3001, type="SERVES_CUSTOMER")
edge(ONT_E02, CX_3002, type="SERVES_CUSTOMER")
edge(ONT_E03, CX_3003, type="SERVES_CUSTOMER")
edge(ONT_E04, CX_3004, type="SERVES_CUSTOMER")

# ── Splitters → service zones (IN_ZONE) ──────────────────────────────────────

edge(S14, ZONE_NORTH, type="IN_ZONE")
edge(S15, ZONE_NORTH, type="IN_ZONE")
edge(S22, ZONE_SOUTH, type="IN_ZONE")
edge(S23, ZONE_SOUTH, type="IN_ZONE")
edge(S31, ZONE_EAST,  type="IN_ZONE")
