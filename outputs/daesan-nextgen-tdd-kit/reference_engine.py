"""Minimal Green reference implementation for the 20x Daesan TDD Test Kit.

Provides:
- SQLite Evidence/Claim Ledger with relative-path doc_id + bi-temporal metadata
- Strict 7-relation ontology + 1-2 hop typed GraphRAG RRF expansion
- Zero-LLM deterministic Contradiction, Cross-Material & Quantitative Anomaly Miner
- LangGraph-compatible Stateful Orchestrator (checkpointer, loop-back, budget cap, HITL interrupt)
- Owner feedback long-term memory that re-ranks mined candidates
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

from contracts import (
    AgentBudget,
    AgentState,
    CriticFn,
    DetectiveFn,
    assert_no_private_leak_fullspan,
    normalize_rel_path,
    validate_iso_date,
    validate_relation,
    validate_temporal_range,
)

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS docs (
    rel_path     TEXT PRIMARY KEY,
    stem         TEXT NOT NULL,
    title        TEXT NOT NULL,
    page_type    TEXT NOT NULL DEFAULT '',
    source_scope TEXT NOT NULL DEFAULT 'public',
    material     TEXT NOT NULL DEFAULT '',
    valid_from   TEXT,
    valid_to     TEXT,
    updated_at   TEXT,
    supersedes   TEXT,
    mtime_ns     INTEGER NOT NULL DEFAULT 0,
    body         TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_docs_stem ON docs(stem);
CREATE INDEX IF NOT EXISTS idx_docs_material ON docs(material);
CREATE INDEX IF NOT EXISTS idx_docs_supersedes ON docs(supersedes);

CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(
    rel_path UNINDEXED,
    title,
    body,
    content='docs',
    content_rowid='rowid',
    tokenize='unicode61 remove_diacritics 2'
);

CREATE TRIGGER IF NOT EXISTS docs_ai AFTER INSERT ON docs BEGIN
    INSERT INTO docs_fts(rowid, rel_path, title, body)
    VALUES (new.rowid, new.rel_path, new.title, new.body);
END;

CREATE TRIGGER IF NOT EXISTS docs_ad AFTER DELETE ON docs BEGIN
    INSERT INTO docs_fts(docs_fts, rowid, rel_path, title, body)
    VALUES ('delete', old.rowid, old.rel_path, old.title, old.body);
END;

CREATE TRIGGER IF NOT EXISTS docs_au AFTER UPDATE ON docs BEGIN
    INSERT INTO docs_fts(docs_fts, rowid, rel_path, title, body)
    VALUES ('delete', old.rowid, old.rel_path, old.title, old.body);
    INSERT INTO docs_fts(rowid, rel_path, title, body)
    VALUES (new.rowid, new.rel_path, new.title, new.body);
END;

CREATE TABLE IF NOT EXISTS typed_edges (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    src_doc       TEXT NOT NULL REFERENCES docs(rel_path) ON DELETE CASCADE,
    dst_doc       TEXT NOT NULL REFERENCES docs(rel_path) ON DELETE CASCADE,
    relation      TEXT NOT NULL,
    weight        REAL NOT NULL DEFAULT 1.0,
    principle_tag TEXT NOT NULL DEFAULT '',
    evidence_note TEXT NOT NULL DEFAULT '',
    UNIQUE(src_doc, dst_doc, relation)
);

CREATE INDEX IF NOT EXISTS idx_edges_src ON typed_edges(src_doc, relation);
CREATE INDEX IF NOT EXISTS idx_edges_dst ON typed_edges(dst_doc, relation);

CREATE TABLE IF NOT EXISTS order_anomalies (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    material            TEXT NOT NULL,
    issue_code          TEXT NOT NULL,
    occurrence_count    INTEGER NOT NULL,
    avg_rework_cost_krw INTEGER NOT NULL,
    linked_doc          TEXT NOT NULL REFERENCES docs(rel_path) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS owner_feedback (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    target_type   TEXT NOT NULL, -- 'material' | 'principle_tag'
    target_value  TEXT NOT NULL,
    verdict       TEXT NOT NULL, -- 'approve' | 'reject'
    reason        TEXT NOT NULL,
    weight_delta  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS workflow_checkpoints (
    run_id     TEXT PRIMARY KEY,
    state_json TEXT NOT NULL
);
"""


class KnowledgeLedger:
    """Isolated SQLite ledger combining P1 temporal identity + P3 typed GraphRAG."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.conn = sqlite3.connect(str(db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA_SQL)

    def close(self) -> None:
        self.conn.close()

    def _detect_supersedes_cycle(self, start_doc: str, target_doc: Optional[str]) -> None:
        if not target_doc:
            return
        if target_doc == start_doc:
            raise ValueError(f"cyclic supersedes: {start_doc} -> {target_doc}")
        visited = {start_doc}
        cur = target_doc
        while cur:
            if cur in visited:
                raise ValueError(f"cyclic supersedes detected involving {cur}")
            visited.add(cur)
            row = self.conn.execute(
                "SELECT supersedes FROM docs WHERE rel_path = ?", (cur,)
            ).fetchone()
            cur = row["supersedes"] if row else None

    def upsert_doc(self, doc: dict[str, Any]) -> None:
        rel_path = normalize_rel_path(doc["rel_path"])
        stem = Path(rel_path).stem
        valid_from = validate_iso_date(doc.get("valid_from"), "valid_from")
        valid_to = validate_iso_date(doc.get("valid_to"), "valid_to")
        updated_at = validate_iso_date(doc.get("updated_at"), "updated_at")
        validate_temporal_range(valid_from, valid_to)
        supersedes = doc.get("supersedes")
        if supersedes is not None:
            supersedes = normalize_rel_path(supersedes)
            self._detect_supersedes_cycle(rel_path, supersedes)

        with self.conn:
            self.conn.execute(
                """
                INSERT INTO docs(
                    rel_path, stem, title, page_type, source_scope, material,
                    valid_from, valid_to, updated_at, supersedes, mtime_ns, body
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(rel_path) DO UPDATE SET
                    stem=excluded.stem, title=excluded.title, page_type=excluded.page_type,
                    source_scope=excluded.source_scope, material=excluded.material,
                    valid_from=excluded.valid_from, valid_to=excluded.valid_to,
                    updated_at=excluded.updated_at, supersedes=excluded.supersedes,
                    mtime_ns=excluded.mtime_ns, body=excluded.body
                """,
                (
                    rel_path,
                    stem,
                    doc["title"],
                    doc.get("page_type", ""),
                    doc.get("source_scope", "public"),
                    doc.get("material", ""),
                    valid_from,
                    valid_to,
                    updated_at,
                    supersedes,
                    int(doc.get("mtime_ns", 0)),
                    doc["body"],
                ),
            )

    def delete_doc(self, rel_path: str) -> None:
        rel_path = normalize_rel_path(rel_path)
        with self.conn:
            self.conn.execute("DELETE FROM docs WHERE rel_path = ?", (rel_path,))

    def move_doc(self, old_rel_path: str, new_rel_path: str) -> None:
        old_rel_path = normalize_rel_path(old_rel_path)
        new_rel_path = normalize_rel_path(new_rel_path)
        row = self.conn.execute(
            "SELECT * FROM docs WHERE rel_path = ?", (old_rel_path,)
        ).fetchone()
        if not row:
            raise KeyError(f"doc not found: {old_rel_path}")
        payload = dict(row)
        payload["rel_path"] = new_rel_path
        with self.conn:
            self.upsert_doc(payload)
            self.conn.execute(
                "UPDATE typed_edges SET src_doc = ? WHERE src_doc = ?",
                (new_rel_path, old_rel_path),
            )
            self.conn.execute(
                "UPDATE typed_edges SET dst_doc = ? WHERE dst_doc = ?",
                (new_rel_path, old_rel_path),
            )
            self.conn.execute("DELETE FROM docs WHERE rel_path = ?", (old_rel_path,))

    def resolve_legacy_stem(self, stem: str) -> Optional[str]:
        """Legacy compatibility: resolve stem ONLY when unambiguous (count == 1)."""
        rows = self.conn.execute(
            "SELECT rel_path FROM docs WHERE stem = ?", (stem,)
        ).fetchall()
        if len(rows) == 1:
            return rows[0]["rel_path"]
        return None

    def add_edge(self, edge: dict[str, Any]) -> None:
        src = normalize_rel_path(edge["src_doc"])
        dst = normalize_rel_path(edge["dst_doc"])
        rel = validate_relation(edge["relation"])
        if src == dst:
            raise ValueError("self-loop edge is not allowed")
        with self.conn:
            self.conn.execute(
                """
                INSERT OR REPLACE INTO typed_edges(
                    src_doc, dst_doc, relation, weight, principle_tag, evidence_note
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    src,
                    dst,
                    rel,
                    float(edge.get("weight", 1.0)),
                    edge.get("principle_tag", ""),
                    edge.get("evidence_note", ""),
                ),
            )

    def add_order_anomaly(self, item: dict[str, Any]) -> None:
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO order_anomalies(
                    material, issue_code, occurrence_count, avg_rework_cost_krw, linked_doc
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    item["material"],
                    item["issue_code"],
                    int(item["occurrence_count"]),
                    int(item["avg_rework_cost_krw"]),
                    normalize_rel_path(item["linked_doc"]),
                ),
            )

    def record_owner_feedback(
        self, target_type: str, target_value: str, verdict: str, reason: str
    ) -> None:
        if verdict not in ("approve", "reject"):
            raise ValueError("verdict must be approve or reject")
        delta = 0.35 if verdict == "approve" else -0.60
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO owner_feedback(target_type, target_value, verdict, reason, weight_delta)
                VALUES (?, ?, ?, ?, ?)
                """,
                (target_type, target_value, verdict, reason, delta),
            )

    def _is_valid_at(self, row: sqlite3.Row, as_of: Optional[str]) -> bool:
        if not as_of:
            return True
        vf, vt = row["valid_from"], row["valid_to"]
        if vf and as_of < vf:
            return False
        if vt and as_of > vt:
            return False
        # Exclude if superseded by another doc already active at `as_of`
        sup = self.conn.execute(
            """
            SELECT rel_path, valid_from, valid_to FROM docs
            WHERE supersedes = ?
            """,
            (row["rel_path"],),
        ).fetchall()
        for s in sup:
            s_vf, s_vt = s["valid_from"], s["valid_to"]
            if (not s_vf or as_of >= s_vf) and (not s_vt or as_of <= s_vt):
                return False
        return True

    def search_hybrid_graph_rrf(
        self,
        query: str,
        as_of: Optional[str] = None,
        vector_ranks: Optional[dict[str, int]] = None,
        expand_hops: int = 1,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """FTS5 + Vector + 1-2 hop Typed GraphRAG RRF search with temporal filtering."""
        validate_iso_date(as_of, "as_of")
        terms = [t.strip() for t in query.split() if t.strip()]
        if not terms:
            return []
        fts_expr = " OR ".join(f'"{t.replace(chr(34), "")}"' for t in terms)

        rows = self.conn.execute(
            """
            SELECT d.*, -bm25(docs_fts, 0.0, 4.0, 1.0) AS bm25_score
            FROM docs_fts JOIN docs d ON d.rowid = docs_fts.rowid
            WHERE docs_fts MATCH ?
            ORDER BY bm25_score DESC, d.rel_path
            """,
            (fts_expr,),
        ).fetchall()

        valid_docs: dict[str, sqlite3.Row] = {}
        token_ranks: dict[str, int] = {}
        for r in rows:
            if not self._is_valid_at(r, as_of):
                continue
            rel = r["rel_path"]
            valid_docs[rel] = r
            token_ranks[rel] = len(token_ranks) + 1

        # Include vector-matched docs (resolved by rel_path or unambiguous legacy stem)
        resolved_vec_ranks: dict[str, int] = {}
        for raw_id, rank in (vector_ranks or {}).items():
            doc_id = raw_id if "/" in raw_id else self.resolve_legacy_stem(raw_id)
            if not doc_id:
                continue
            r = self.conn.execute(
                "SELECT * FROM docs WHERE rel_path = ?", (doc_id,)
            ).fetchone()
            if r and self._is_valid_at(r, as_of):
                valid_docs[doc_id] = r
                resolved_vec_ranks[doc_id] = rank

        # 1-2 hop typed graph expansion from seed hits
        graph_boost: dict[str, float] = {}
        graph_paths: dict[str, list[str]] = {}
        frontier = set(token_ranks.keys()) | set(resolved_vec_ranks.keys())
        visited = set(frontier)
        for hop in range(1, max(0, expand_hops) + 1):
            next_frontier: set[str] = set()
            decay = 0.5 ** (hop - 1)
            for node in frontier:
                edges = self.conn.execute(
                    """
                    SELECT src_doc, dst_doc, relation, weight FROM typed_edges
                    WHERE (src_doc = ? OR dst_doc = ?) AND relation != 'supersedes'
                    """,
                    (node, node),
                ).fetchall()
                for e in edges:
                    neighbor = e["dst_doc"] if e["src_doc"] == node else e["src_doc"]
                    r = self.conn.execute(
                        "SELECT * FROM docs WHERE rel_path = ?", (neighbor,)
                    ).fetchone()
                    if not r or not self._is_valid_at(r, as_of):
                        continue
                    valid_docs[neighbor] = r
                    bonus = (1.0 / (60.0 + hop)) * float(e["weight"]) * decay
                    graph_boost[neighbor] = graph_boost.get(neighbor, 0.0) + bonus
                    graph_paths.setdefault(neighbor, []).append(
                        f"{node} -[{e['relation']}]-> {neighbor}"
                    )
                    if neighbor not in visited:
                        next_frontier.add(neighbor)
                        visited.add(neighbor)
            frontier = next_frontier

        scored: list[dict[str, Any]] = []
        for rel, row in valid_docs.items():
            score = 0.0
            if rel in token_ranks:
                score += 1.0 / (60.0 + token_ranks[rel])
            if rel in resolved_vec_ranks:
                score += 1.0 / (60.0 + resolved_vec_ranks[rel])
            score += graph_boost.get(rel, 0.0)
            scored.append(
                {
                    "rel_path": rel,
                    "title": row["title"],
                    "material": row["material"],
                    "valid_from": row["valid_from"],
                    "valid_to": row["valid_to"],
                    "score": round(score, 6),
                    "graph_paths": graph_paths.get(rel, []),
                }
            )
        scored.sort(key=lambda x: (-x["score"], x["rel_path"]))
        return scored[:limit]

    def _feedback_multiplier(self, material: str, principle_tag: str) -> float:
        delta = 0.0
        rows = self.conn.execute(
            """
            SELECT weight_delta FROM owner_feedback
            WHERE (target_type = 'material' AND target_value = ?)
               OR (target_type = 'principle_tag' AND target_value = ?)
            """,
            (material, principle_tag),
        ).fetchall()
        for r in rows:
            delta += float(r["weight_delta"])
        return max(0.1, 1.0 + delta)

    def mine_edge_candidates(self) -> list[dict[str, Any]]:
        """Deterministic zero-LLM miner: contradictions, cross-material principles,
        temporal reversals, and quantitative order anomalies."""
        candidates: list[dict[str, Any]] = []

        # 1. Contradictions & Cross-Material Principles & Supersedes
        rows = self.conn.execute(
            """
            SELECT e.relation, e.weight, e.principle_tag, e.evidence_note,
                   s.rel_path AS src_path, s.material AS src_mat, s.title AS src_title,
                   d.rel_path AS dst_path, d.material AS dst_mat, d.title AS dst_title
            FROM typed_edges e
            JOIN docs s ON s.rel_path = e.src_doc
            JOIN docs d ON d.rel_path = e.dst_doc
            """
        ).fetchall()
        for r in rows:
            kind = (
                "contradiction"
                if r["relation"] == "contradicts"
                else "temporal_reversal"
                if r["relation"] == "supersedes"
                else "cross_material_principle"
                if r["src_mat"] != r["dst_mat"]
                else "process_dependency"
            )
            base_score = float(r["weight"])
            mult = self._feedback_multiplier(r["src_mat"], r["principle_tag"])
            candidates.append(
                {
                    "kind": kind,
                    "relation": r["relation"],
                    "material": r["src_mat"],
                    "principle_tag": r["principle_tag"],
                    "docs": [r["src_path"], r["dst_path"]],
                    "summary": r["evidence_note"],
                    "priority_score": round(base_score * mult, 4),
                }
            )

        # 2. Quantitative order anomalies joined with field docs
        anomalies = self.conn.execute(
            """
            SELECT a.*, d.title FROM order_anomalies a
            JOIN docs d ON d.rel_path = a.linked_doc
            """
        ).fetchall()
        for a in anomalies:
            impact = min(2.0, (a["occurrence_count"] * a["avg_rework_cost_krw"]) / 2_000_000.0)
            mult = self._feedback_multiplier(a["material"], a["issue_code"])
            candidates.append(
                {
                    "kind": "quantitative_anomaly",
                    "relation": "order_rework_signal",
                    "material": a["material"],
                    "principle_tag": a["issue_code"],
                    "docs": [a["linked_doc"]],
                    "summary": f"{a['material']} {a['issue_code']} ({a['occurrence_count']}건, 평균 {a['avg_rework_cost_krw']}원)",
                    "priority_score": round((0.8 + impact) * mult, 4),
                }
            )

        candidates.sort(key=lambda x: (-x["priority_score"], x["kind"], x["material"]))
        return candidates


class AgenticWorkflowRunner:
    """LangGraph-compatible state machine with budget caps, privacy guards,
    cross-model critic loop-back, and Human-in-the-Loop checkpointing."""

    def __init__(
        self,
        ledger: KnowledgeLedger,
        detective_fn: DetectiveFn,
        critic_fn: CriticFn,
        private_hits: Optional[dict[str, dict[str, Any]]] = None,
        budget: Optional[AgentBudget] = None,
    ) -> None:
        self.ledger = ledger
        self.detective_fn = detective_fn
        self.critic_fn = critic_fn
        self.private_hits = private_hits or {}
        self.budget = budget or AgentBudget()

    def _save_checkpoint(self, state: AgentState) -> None:
        payload = json.dumps(state.__dict__, ensure_ascii=False)
        with self.ledger.conn:
            self.ledger.conn.execute(
                """
                INSERT OR REPLACE INTO workflow_checkpoints(run_id, state_json)
                VALUES (?, ?)
                """,
                (state.run_id, payload),
            )

    def load_checkpoint(self, run_id: str) -> Optional[AgentState]:
        row = self.ledger.conn.execute(
            "SELECT state_json FROM workflow_checkpoints WHERE run_id = ?", (run_id,)
        ).fetchone()
        if not row:
            return None
        return AgentState(**json.loads(row["state_json"]))

    def run_until_interrupt(self, state: AgentState, as_of: str = "2026-12-18") -> AgentState:
        """Execute mine -> detective <-> red_team -> value_gate -> HITL interrupt."""
        while True:
            if (
                state.hops_used >= self.budget.max_hops
                or state.loops_used >= self.budget.max_loops
                or state.tokens_used >= self.budget.max_tokens
            ):
                state.status = "budget_exceeded"
                state.hold_reasons.append("budget_limit_reached")
                state.trace.append("stop:budget_exceeded")
                self._save_checkpoint(state)
                return state

            # Node 1: Detective multi-hop RAG
            state.status = "investigating"
            state.hops_used += 1
            query = f"{state.candidate_pair.get('material', '')} {state.candidate_pair.get('summary', '')}"
            bundle = self.ledger.search_hybrid_graph_rrf(
                query=query, as_of=as_of, expand_hops=2, limit=5
            )
            state.evidence_bundle = bundle

            # Privacy gate before any external model call
            assert_no_private_leak_fullspan(
                json.dumps(bundle, ensure_ascii=False), self.private_hits
            )

            hyp, used_tokens, gen_family = self.detective_fn(state, bundle)
            state.hypothesis = hyp
            state.tokens_used += used_tokens
            state.generator_family = gen_family
            state.trace.append(f"detective:loop{state.loops_used}")

            # Privacy gate on generated payload before critic call
            assert_no_private_leak_fullspan(
                json.dumps(hyp, ensure_ascii=False), self.private_hits
            )

            if state.tokens_used > self.budget.max_tokens:
                state.status = "budget_exceeded"
                state.hold_reasons.append("token_budget_exceeded")
                state.trace.append("stop:token_budget_exceeded")
                self._save_checkpoint(state)
                return state

            # Node 2: Red-Team Critic
            state.status = "critiquing"
            critique, critic_tokens, critic_family = self.critic_fn(state)
            state.critic_feedback = critique
            state.tokens_used += critic_tokens
            state.critic_family = critic_family
            state.trace.append(f"critic:loop{state.loops_used}")

            # Conditional edge: loop back if critic says needs_more_evidence
            if critique.get("needs_more_evidence"):
                state.loops_used += 1
                state.trace.append("edge:loop_back_to_detective")
                continue

            # Node 3: Value & Cross-Model Gate
            state.status = "gated"
            reasons: list[str] = []
            if state.generator_family == state.critic_family:
                reasons.append("same_model_family_critic")
            if not critique.get("citation_supported", False):
                reasons.append("citation_not_supported")
            if critique.get("overgeneralized", False):
                reasons.append("overgeneralized_claim")
            if len(state.candidate_pair.get("docs", [])) < 1:
                reasons.append("missing_source_docs")

            if reasons:
                state.status = "held"
                state.hold_reasons.extend(reasons)
                state.trace.append("stop:held")
                self._save_checkpoint(state)
                return state

            # Node 4: Human-in-the-Loop Interrupt (checkpoint and wait for owner)
            state.status = "awaiting_human"
            state.trace.append("interrupt:awaiting_human")
            self._save_checkpoint(state)
            return state

    def resume_with_human_decision(
        self, run_id: str, verdict: str, reason: str
    ) -> AgentState:
        """Resume from checkpoint after owner decision and update long-term memory."""
        state = self.load_checkpoint(run_id)
        if not state or state.status != "awaiting_human":
            raise ValueError(f"run {run_id!r} is not awaiting human decision")
        state.human_decision = {"verdict": verdict, "reason": reason}
        state.status = "approved" if verdict == "approve" else "held"
        state.trace.append(f"human:{verdict}")

        material = state.candidate_pair.get("material", "")
        principle = state.candidate_pair.get("principle_tag", "")
        if material:
            self.ledger.record_owner_feedback("material", material, verdict, reason)
        if principle:
            self.ledger.record_owner_feedback("principle_tag", principle, verdict, reason)

        self._save_checkpoint(state)
        return state
