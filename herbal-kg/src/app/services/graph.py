"""图谱双通道：Neo4j HTTP 优先，离线 cypher 解析兜底。"""
import base64
import json
import re
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CYPHER_PATH = ROOT / "kg_gold.cypher"
NEO4J_URL = "http://127.0.0.1:7474/db/neo4j/query/v2"
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "bencao123"

LABEL_PREFIX = {
    "Herb": "herb", "Property": "prop", "Indication": "ind", "Formula": "formula",
    "Alias": "alias", "Origin": "origin", "Meridian": "meridian", "Book": "book",
    "Category": "cat", "Person": "person", "Part": "part", "Harvest": "harvest",
    "ProcessingMethod": "processing", "ClassicalText": "text", "Pattern": "pattern",
    "Acupoint": "acupoint", "Conflict": "conflict", "Drug": "drug",
}
EDGE_LABEL = {
    "HAS_PROPERTY": "性味", "HAS_ALIAS": "别名", "HAS_INDICATION": "主治",
    "HAS_ORIGIN": "产地", "HAS_HARVEST": "采收", "HAS_FORMULA": "附方",
    "MENTIONED_IN": "出处", "CITED_BY": "引据", "BELONGS_TO": "归部",
    "HAS_MERIDIAN": "归经", "HAS_PART": "部位", "HAS_PROCESSING": "炮制",
}

NODE_RE = re.compile(
    r"(?:MERGE|CREATE)\s*\(\w+:(\w+)\s*\{name:\s*'((?:[^'\\]|\\.)*)'\}"
)
EDGE_RE = re.compile(
    r"MATCH\s*\(a:(\w+)\s*\{name:\s*'((?:[^'\\]|\\.)*)'\}\),"
    r"\s*\(b:(\w+)\s*\{name:\s*'((?:[^'\\]|\\.)*)'\}\)"
    r"\s*(?:MERGE|CREATE)\s*\(a\)-\[r:(\w+)\]->\(b\)"
)


def _unescape(s):
    return s.replace("\\'", "'").replace("\\\\", "\\")


def _node_id(label, name):
    return f"{LABEL_PREFIX.get(label, label.lower())}:{name}"


class GraphService:
    def __init__(self, probe=True):
        self.mode = "json"
        self.nodes = {}
        self.edges = []
        self._parse_cypher()
        if probe:
            self._probe_neo4j()

    def _parse_cypher(self):
        text = CYPHER_PATH.read_text(encoding="utf-8")
        for m in NODE_RE.finditer(text):
            label, name = m.group(1), _unescape(m.group(2))
            nid = _node_id(label, name)
            self.nodes.setdefault(nid, {"id": nid, "label": name, "type": label})
        for m in EDGE_RE.finditer(text):
            la, na, lb, nb, rel = m.groups()
            src = _node_id(la, _unescape(na))
            tgt = _node_id(lb, _unescape(nb))
            edge = {"source": src, "target": tgt, "type": rel, "label": EDGE_LABEL.get(rel, rel)}
            self.edges.append(edge)
            self.nodes.setdefault(src, {"id": src, "label": _unescape(na), "type": la})
            self.nodes.setdefault(tgt, {"id": tgt, "label": _unescape(nb), "type": lb})

    def _probe_neo4j(self):
        try:
            rows = self._neo4j_query("RETURN 1 AS ok", {}, timeout=3.0)
            if rows and rows[0] and rows[0][0] == 1:
                self.mode = "neo4j"
        except Exception:
            self.mode = "json"

    def _neo4j_query(self, statement, parameters, timeout=8.0):
        body = json.dumps({"statement": statement, "parameters": parameters}).encode("utf-8")
        auth = base64.b64encode(f"{NEO4J_USER}:{NEO4J_PASSWORD}".encode("utf-8")).decode("ascii")
        req = urllib.request.Request(
            NEO4J_URL,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Basic {auth}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return payload.get("data", {}).get("values", []) or []

    def subgraph(self, name, depth=1, limit=80):
        if self.mode == "neo4j":
            try:
                return self._neo4j_subgraph(name, depth, limit)
            except Exception:
                pass
        return self._offline_subgraph(name, depth, limit)

    def _offline_subgraph(self, name, depth, limit):
        focus_id = _node_id("Herb", name)
        nodes = {focus_id: {"id": focus_id, "label": name, "type": "Herb", "focus": True}}
        edges = []
        frontier = {focus_id}
        for _ in range(depth):
            new_frontier = set()
            for e in self.edges:
                src_in = e["source"] in frontier
                tgt_in = e["target"] in frontier
                if not (src_in or tgt_in):
                    continue
                if e not in edges:
                    edges.append(e)
                if src_in and e["target"] not in nodes:
                    nodes[e["target"]] = dict(
                        self.nodes.get(e["target"], {"id": e["target"], "label": e["target"], "type": "Other"})
                    )
                    new_frontier.add(e["target"])
                if tgt_in and e["source"] not in nodes:
                    nodes[e["source"]] = dict(
                        self.nodes.get(e["source"], {"id": e["source"], "label": e["source"], "type": "Other"})
                    )
                    new_frontier.add(e["source"])
            frontier = new_frontier
            if not frontier:
                break
        truncated = len(edges) > limit
        if truncated:
            edges = edges[:limit]
        return {
            "mode": "json", "name": name, "depth": depth, "truncated": truncated,
            "nodes": list(nodes.values()), "edges": edges,
        }

    def _neo4j_subgraph(self, name, depth, limit):
        d = int(depth)
        focus_id = _node_id("Herb", name)
        nodes = {focus_id: {"id": focus_id, "label": name, "type": "Herb", "focus": True}}
        edges = []

        node_rows = self._neo4j_query(
            f"MATCH path = (h:Herb {{name: $name}})-[*1..{d}]-(m) "
            "UNWIND nodes(path) AS n RETURN DISTINCT labels(n)[0] AS label, n.name AS name",
            {"name": name},
        )
        for row in node_rows:
            label, nname = row[0], row[1]
            if not nname:
                continue
            nid = _node_id(label, nname)
            nodes.setdefault(nid, {"id": nid, "label": nname, "type": label})

        edge_rows = self._neo4j_query(
            f"MATCH path = (h:Herb {{name: $name}})-[*1..{d}]-(m) "
            "UNWIND relationships(path) AS r "
            "RETURN DISTINCT startNode(r).name AS sn, labels(startNode(r))[0] AS sl, "
            "endNode(r).name AS en, labels(endNode(r))[0] AS el, type(r) AS rel",
            {"name": name},
        )
        for row in edge_rows:
            sn, sl, en, el, rel = row
            if not sn or not en:
                continue
            edge = {
                "source": _node_id(sl, sn),
                "target": _node_id(el, en),
                "type": rel,
                "label": EDGE_LABEL.get(rel, rel),
            }
            if edge not in edges:
                edges.append(edge)

        truncated = len(edges) > limit
        if truncated:
            edges = edges[:limit]
        return {
            "mode": "neo4j", "name": name, "depth": depth, "truncated": truncated,
            "nodes": list(nodes.values()), "edges": edges,
        }
