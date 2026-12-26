"""P3: Lightweight SQLite Typed GraphRAG with Bi-Temporal Filtering & Cross-Material Principle Mining."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
TDD_KIT_DIR = REPO_ROOT / "outputs" / "daesan-nextgen-tdd-kit"
HARNESS_DIR = REPO_ROOT / "outputs" / "daesan-nextgen-harness"
for p in (str(TDD_KIT_DIR), str(HARNESS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from contracts import (  # noqa: E402
    ALLOWED_RELATIONS,
    normalize_rel_path,
    validate_iso_date,
    validate_relation,
    validate_temporal_range,
)
from safety_guard import assert_isolated_path  # noqa: E402

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS docs (
    rel_path TEXT PRIMARY KEY,
    material_family TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    source_url TEXT,
    valid_from TEXT,
    valid_to TEXT,
    updated_at TEXT,
    supersedes TEXT
);

CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(
    rel_path UNINDEXED,
    title,
    body,
    tokenize = 'unicode61'
);

CREATE TABLE IF NOT EXISTS graph_nodes (
    node_id TEXT PRIMARY KEY,
    node_type TEXT NOT NULL, -- material | spec | myth | defect | condition | principle
    material_family TEXT NOT NULL,
    label TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS typed_edges (
    edge_id INTEGER PRIMARY KEY AUTOINCREMENT,
    src_node TEXT NOT NULL REFERENCES graph_nodes(node_id) ON DELETE CASCADE,
    relation TEXT NOT NULL,
    dst_node TEXT NOT NULL REFERENCES graph_nodes(node_id) ON DELETE CASCADE,
    source_doc TEXT NOT NULL REFERENCES docs(rel_path) ON DELETE CASCADE,
    evidence_quote TEXT NOT NULL,
    scope_limit TEXT NOT NULL DEFAULT '',
    valid_from TEXT,
    valid_to TEXT,
    UNIQUE(src_node, relation, dst_node, source_doc)
);

CREATE INDEX IF NOT EXISTS idx_edges_rel ON typed_edges(relation);
CREATE INDEX IF NOT EXISTS idx_edges_src ON typed_edges(src_node);
CREATE INDEX IF NOT EXISTS idx_edges_dst ON typed_edges(dst_node);
CREATE INDEX IF NOT EXISTS idx_nodes_family ON graph_nodes(material_family, node_type);
"""


def _is_valid_at(valid_from: Optional[str], valid_to: Optional[str], as_of: Optional[str]) -> bool:
    if not as_of:
        return True
    if valid_from and valid_to and valid_from > valid_to:
        return False
    if valid_from and as_of < valid_from:
        return False
    if valid_to and as_of > valid_to:
        return False
    return True


class TypedGraphRAGEngine:
    """Persistent SQLite FTS5 + 7-Relation Bi-Temporal Typed GraphRAG Engine."""

    def __init__(self, db_path: str | Path) -> None:
        if str(db_path) != ":memory:":
            assert_isolated_path(db_path)
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db_path = str(db_path)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA_SQL)

    def close(self) -> None:
        self.conn.close()

    def upsert_doc(
        self,
        rel_path: str,
        material_family: str,
        title: str,
        body: str,
        source_url: str = "",
        valid_from: Optional[str] = None,
        valid_to: Optional[str] = None,
        updated_at: Optional[str] = None,
        supersedes: Optional[str] = None,
    ) -> None:
        rel_path = normalize_rel_path(rel_path)
        validate_temporal_range(valid_from, valid_to)
        validate_iso_date(updated_at, "updated_at")
        if supersedes:
            supersedes = normalize_rel_path(supersedes)

        with self.conn:
            self.conn.execute(
                """
                INSERT INTO docs(rel_path, material_family, title, body, source_url, valid_from, valid_to, updated_at, supersedes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(rel_path) DO UPDATE SET
                    material_family=excluded.material_family,
                    title=excluded.title,
                    body=excluded.body,
                    source_url=excluded.source_url,
                    valid_from=excluded.valid_from,
                    valid_to=excluded.valid_to,
                    updated_at=excluded.updated_at,
                    supersedes=excluded.supersedes
                """,
                (rel_path, material_family, title, body, source_url, valid_from, valid_to, updated_at, supersedes),
            )
            self.conn.execute("DELETE FROM docs_fts WHERE rel_path = ?", (rel_path,))
            self.conn.execute(
                "INSERT INTO docs_fts(rel_path, title, body) VALUES (?, ?, ?)",
                (rel_path, title, body),
            )

    def upsert_node(
        self,
        node_id: str,
        node_type: str,
        material_family: str,
        label: str,
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        if node_type not in {"material", "spec", "myth", "defect", "condition", "principle"}:
            raise ValueError(f"unsupported node_type: {node_type!r}")
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO graph_nodes(node_id, node_type, material_family, label, metadata_json)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(node_id) DO UPDATE SET
                    node_type=excluded.node_type,
                    material_family=excluded.material_family,
                    label=excluded.label,
                    metadata_json=excluded.metadata_json
                """,
                (node_id, node_type, material_family, label, json.dumps(metadata or {}, ensure_ascii=False)),
            )

    def add_typed_edge(
        self,
        src_node: str,
        relation: str,
        dst_node: str,
        source_doc: str,
        evidence_quote: str,
        scope_limit: str = "",
        valid_from: Optional[str] = None,
        valid_to: Optional[str] = None,
    ) -> None:
        validate_relation(relation)
        source_doc = normalize_rel_path(source_doc)
        validate_temporal_range(valid_from, valid_to)
        if not evidence_quote or len(evidence_quote.strip()) < 6:
            raise ValueError("evidence_quote must be a non-empty grounded excerpt")

        # Verify quote actually appears in source_doc body (strict grounding)
        row = self.conn.execute("SELECT body FROM docs WHERE rel_path = ?", (source_doc,)).fetchone()
        if not row:
            raise ValueError(f"source_doc not found in ledger: {source_doc}")
        if evidence_quote.strip() not in row["body"]:
            raise ValueError(f"ungrounded evidence_quote not found verbatim in {source_doc}")

        with self.conn:
            self.conn.execute(
                """
                INSERT OR REPLACE INTO typed_edges(
                    src_node, relation, dst_node, source_doc, evidence_quote, scope_limit, valid_from, valid_to
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (src_node, relation, dst_node, source_doc, evidence_quote.strip(), scope_limit.strip(), valid_from, valid_to),
            )

    def _active_superseded_docs(self, as_of: Optional[str]) -> set[str]:
        rows = self.conn.execute(
            "SELECT rel_path, valid_from, valid_to, supersedes FROM docs WHERE supersedes IS NOT NULL"
        ).fetchall()
        superseded: set[str] = set()
        for r in rows:
            if _is_valid_at(r["valid_from"], r["valid_to"], as_of):
                if r["supersedes"] != r["rel_path"]:
                    superseded.add(r["supersedes"])
        return superseded

    def search_fts_temporal(self, query: str, as_of: Optional[str] = None, limit: int = 10) -> list[dict[str, Any]]:
        tokens = [t.strip() for t in query.replace('"', " ").split() if t.strip()]
        if not tokens:
            return []
        fts_query = " OR ".join(f'"{t}"' for t in tokens)
        superseded = self._active_superseded_docs(as_of)
        rows = self.conn.execute(
            """
            SELECT d.rel_path, d.material_family, d.title, d.source_url, d.valid_from, d.valid_to, d.updated_at, d.supersedes,
                   bm25(docs_fts) AS bm25_score
            FROM docs_fts
            JOIN docs d ON d.rel_path = docs_fts.rel_path
            WHERE docs_fts MATCH ?
            ORDER BY bm25_score ASC
            LIMIT ?
            """,
            (fts_query, limit * 3),
        ).fetchall()
        results: list[dict[str, Any]] = []
        for r in rows:
            if r["rel_path"] in superseded:
                continue
            if not _is_valid_at(r["valid_from"], r["valid_to"], as_of):
                continue
            results.append(dict(r))
            if len(results) >= limit:
                break
        return results

    def traverse_typed_neighbors(
        self,
        start_node: str,
        as_of: Optional[str] = None,
        relations: Optional[set[str]] = None,
        max_hops: int = 2,
    ) -> list[dict[str, Any]]:
        """Multi-hop BFS over bi-temporally valid typed edges."""
        if relations:
            for r in relations:
                validate_relation(r)
        superseded = self._active_superseded_docs(as_of)
        visited: set[str] = {start_node}
        frontier: set[str] = {start_node}
        collected_edges: list[dict[str, Any]] = []

        for hop in range(1, max_hops + 1):
            if not frontier:
                break
            placeholders = ",".join("?" for _ in frontier)
            rows = self.conn.execute(
                f"""
                SELECT e.*, s.label AS src_label, s.node_type AS src_type, s.material_family AS src_family,
                       t.label AS dst_label, t.node_type AS dst_type, t.material_family AS dst_family,
                       d.valid_from AS doc_vf, d.valid_to AS doc_vt, d.source_url
                FROM typed_edges e
                JOIN graph_nodes s ON s.node_id = e.src_node
                JOIN graph_nodes t ON t.node_id = e.dst_node
                JOIN docs d ON d.rel_path = e.source_doc
                WHERE e.src_node IN ({placeholders}) OR e.dst_node IN ({placeholders})
                """,
                list(frontier) + list(frontier),
            ).fetchall()
            next_frontier: set[str] = set()
            for r in rows:
                if relations and r["relation"] not in relations:
                    continue
                if r["source_doc"] in superseded:
                    continue
                if not _is_valid_at(r["doc_vf"], r["doc_vt"], as_of):
                    continue
                if not _is_valid_at(r["valid_from"], r["valid_to"], as_of):
                    continue
                edge_dict = dict(r)
                edge_dict["hop"] = hop
                collected_edges.append(edge_dict)
                for n in (r["src_node"], r["dst_node"]):
                    if n not in visited:
                        visited.add(n)
                        next_frontier.add(n)
            frontier = next_frontier
        return collected_edges

    def mine_cross_material_principles(self, as_of: Optional[str] = None) -> list[dict[str, Any]]:
        """P3 Core Value: Discover shared cross-material principles spanning >= 2 distinct material families."""
        superseded = self._active_superseded_docs(as_of)
        rows = self.conn.execute(
            """
            SELECT e.*, s.label AS src_label, s.node_type AS src_type, s.material_family AS src_family,
                   t.label AS dst_label, t.node_type AS dst_type, t.material_family AS dst_family,
                   d.valid_from AS doc_vf, d.valid_to AS doc_vt, d.source_url, d.title AS doc_title
            FROM typed_edges e
            JOIN graph_nodes s ON s.node_id = e.src_node
            JOIN graph_nodes t ON t.node_id = e.dst_node
            JOIN docs d ON d.rel_path = e.source_doc
            WHERE t.node_type = 'principle' OR s.node_type = 'principle'
            """
        ).fetchall()

        grouped: dict[str, dict[str, Any]] = {}
        for r in rows:
            if r["source_doc"] in superseded:
                continue
            if not _is_valid_at(r["doc_vf"], r["doc_vt"], as_of):
                continue
            if not _is_valid_at(r["valid_from"], r["valid_to"], as_of):
                continue

            if r["dst_type"] == "principle":
                p_id, p_label = r["dst_node"], r["dst_label"]
                other_family, other_label = r["src_family"], r["src_label"]
            else:
                p_id, p_label = r["src_node"], r["src_label"]
                other_family, other_label = r["dst_family"], r["dst_label"]

            bucket = grouped.setdefault(
                p_id,
                {
                    "principle_id": p_id,
                    "principle_label": p_label,
                    "material_families": set(),
                    "evidence_items": [],
                },
            )
            bucket["material_families"].add(other_family)
            bucket["evidence_items"].append(
                {
                    "material_family": other_family,
                    "entity_label": other_label,
                    "relation": r["relation"],
                    "source_doc": r["source_doc"],
                    "doc_title": r["doc_title"],
                    "source_url": r["source_url"],
                    "evidence_quote": r["evidence_quote"],
                    "scope_limit": r["scope_limit"],
                }
            )

        principles: list[dict[str, Any]] = []
        for b in grouped.values():
            families = sorted(b["material_families"])
            if len(families) >= 2:
                principles.append(
                    {
                        "principle_id": b["principle_id"],
                        "principle_label": b["principle_label"],
                        "material_families": families,
                        "cross_material_count": len(families),
                        "evidence_items": b["evidence_items"],
                    }
                )
        principles.sort(key=lambda x: (-x["cross_material_count"], x["principle_id"]))
        return principles

    def stats(self) -> dict[str, Any]:
        docs_n = self.conn.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
        nodes_n = self.conn.execute("SELECT COUNT(*) FROM graph_nodes").fetchone()[0]
        edges_n = self.conn.execute("SELECT COUNT(*) FROM typed_edges").fetchone()[0]
        families = [
            r[0]
            for r in self.conn.execute("SELECT DISTINCT material_family FROM docs ORDER BY material_family").fetchall()
        ]
        return {
            "docs": docs_n,
            "nodes": nodes_n,
            "typed_edges": edges_n,
            "material_families": families,
            "allowed_relations": sorted(ALLOWED_RELATIONS),
        }
