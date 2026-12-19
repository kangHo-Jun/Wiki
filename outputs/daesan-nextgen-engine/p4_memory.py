"""P4: Short-Term Memory (STM) & Long-Term Memory (LTM) Lifecycle Manager in SQLite."""
from __future__ import annotations

import hashlib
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

from contracts import validate_iso_date, validate_temporal_range  # noqa: E402
from safety_guard import assert_isolated_path  # noqa: E402

MEMORY_SCHEMA_SQL = """
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS stm_inbox (
    stm_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    material_family TEXT NOT NULL,
    hypothesis_title TEXT NOT NULL,
    claim_text TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    scope_limit TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 0.5,
    status TEXT NOT NULL DEFAULT 'pending', -- pending | promoted | rejected | expired
    reject_reason TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ltm_knowledge (
    ltm_id TEXT PRIMARY KEY,
    fingerprint TEXT UNIQUE NOT NULL,
    material_family TEXT NOT NULL,
    title TEXT NOT NULL,
    myth_busted TEXT NOT NULL,
    verified_insight TEXT NOT NULL,
    cross_material_principle TEXT NOT NULL DEFAULT '',
    evidence_json TEXT NOT NULL,
    scope_limit TEXT NOT NULL,
    action_checklist_json TEXT NOT NULL,
    score_total REAL NOT NULL,
    score_breakdown_json TEXT NOT NULL,
    valid_from TEXT,
    valid_to TEXT,
    supersedes_ltm_id TEXT,
    status TEXT NOT NULL DEFAULT 'active', -- active | superseded | demoted
    demote_reason TEXT DEFAULT '',
    promoted_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ltm_status ON ltm_knowledge(status, material_family);
CREATE INDEX IF NOT EXISTS idx_stm_status ON stm_inbox(status, session_id);
"""


def _claim_fingerprint(material_family: str, title: str, verified_insight: str) -> str:
    raw = f"{material_family.strip().lower()}::{title.strip().lower()}::{verified_insight.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


class MemoryLedger:
    """Manages Short-Term working memory (STM) and Verified Long-Term knowledge (LTM)."""

    def __init__(self, db_path: str | Path) -> None:
        if str(db_path) != ":memory:":
            assert_isolated_path(db_path)
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(MEMORY_SCHEMA_SQL)

    def close(self) -> None:
        self.conn.close()

    def ingest_to_stm(
        self,
        stm_id: str,
        session_id: str,
        material_family: str,
        hypothesis_title: str,
        claim_text: str,
        evidence_items: list[dict[str, Any]],
        scope_limit: str,
        created_at: str,
        confidence: float = 0.6,
    ) -> None:
        validate_iso_date(created_at, "created_at")
        with self.conn:
            self.conn.execute(
                """
                INSERT OR REPLACE INTO stm_inbox(
                    stm_id, session_id, material_family, hypothesis_title, claim_text,
                    evidence_json, scope_limit, confidence, status, reject_reason, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', '', ?)
                """,
                (
                    stm_id,
                    session_id,
                    material_family,
                    hypothesis_title,
                    claim_text,
                    json.dumps(evidence_items, ensure_ascii=False),
                    scope_limit,
                    confidence,
                    created_at,
                ),
            )

    def reject_stm(self, stm_id: str, reason: str) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE stm_inbox SET status = 'rejected', reject_reason = ? WHERE stm_id = ?",
                (reason, stm_id),
            )

    def promote_to_ltm(
        self,
        stm_id: str,
        ltm_id: str,
        material_family: str,
        title: str,
        myth_busted: str,
        verified_insight: str,
        cross_material_principle: str,
        evidence_items: list[dict[str, Any]],
        scope_limit: str,
        action_checklist: list[str],
        score_total: float,
        score_breakdown: dict[str, float],
        promoted_at: str,
        valid_from: Optional[str] = None,
        valid_to: Optional[str] = None,
        supersedes_ltm_id: Optional[str] = None,
        approved_content_hash: Optional[str] = None,
    ) -> dict[str, Any]:
        from semantic_verifier import compute_candidate_content_hash

        validate_iso_date(promoted_at, "promoted_at")
        validate_temporal_range(valid_from, valid_to)

        actual_hash = compute_candidate_content_hash(
            {
                "material_family": material_family,
                "title": title,
                "myth_busted": myth_busted,
                "verified_insight": verified_insight,
                "cross_material_principle": cross_material_principle,
                "evidence": evidence_items,
                "scope_limit": scope_limit,
                "action_checklist": action_checklist,
                "valid_from": valid_from or "",
                "valid_to": valid_to or "",
            }
        )
        if approved_content_hash is not None and actual_hash != approved_content_hash:
            self.reject_stm(stm_id, "approval invalidated: content changed after human approval")
            return {
                "promoted": False,
                "reason": "approval_invalidated",
                "expected_hash": approved_content_hash,
                "actual_hash": actual_hash,
            }

        fp = _claim_fingerprint(material_family, title, verified_insight)

        # Duplicate check against existing active LTM
        dup = self.conn.execute(
            "SELECT ltm_id FROM ltm_knowledge WHERE fingerprint = ? AND status = 'active'",
            (fp,),
        ).fetchone()
        if dup:
            self.reject_stm(stm_id, f"duplicate of active LTM {dup['ltm_id']}")
            return {"promoted": False, "reason": "duplicate", "existing_ltm_id": dup["ltm_id"]}

        with self.conn:
            if supersedes_ltm_id:
                self.conn.execute(
                    "UPDATE ltm_knowledge SET status = 'superseded' WHERE ltm_id = ? AND status = 'active'",
                    (supersedes_ltm_id,),
                )
            self.conn.execute(
                """
                INSERT INTO ltm_knowledge(
                    ltm_id, fingerprint, material_family, title, myth_busted, verified_insight,
                    cross_material_principle, evidence_json, scope_limit, action_checklist_json,
                    score_total, score_breakdown_json, valid_from, valid_to, supersedes_ltm_id,
                    status, demote_reason, promoted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', '', ?)
                """,
                (
                    ltm_id,
                    fp,
                    material_family,
                    title,
                    myth_busted,
                    verified_insight,
                    cross_material_principle,
                    json.dumps(evidence_items, ensure_ascii=False),
                    scope_limit,
                    json.dumps(action_checklist, ensure_ascii=False),
                    score_total,
                    json.dumps(score_breakdown, ensure_ascii=False),
                    valid_from,
                    valid_to,
                    supersedes_ltm_id,
                    promoted_at,
                ),
            )
            self.conn.execute("UPDATE stm_inbox SET status = 'promoted' WHERE stm_id = ?", (stm_id,))
        return {"promoted": True, "ltm_id": ltm_id, "content_hash": actual_hash}

    def demote_ltm(self, ltm_id: str, reason: str) -> None:
        """Demote a previously promoted LTM card when counter-evidence invalidates it."""
        with self.conn:
            self.conn.execute(
                "UPDATE ltm_knowledge SET status = 'demoted', demote_reason = ? WHERE ltm_id = ?",
                (reason, ltm_id),
            )

    def list_active_ltm(self, as_of: Optional[str] = None, material_family: Optional[str] = None) -> list[dict[str, Any]]:
        if as_of:
            validate_iso_date(as_of, "as_of")
        sql = "SELECT * FROM ltm_knowledge WHERE status = 'active'"
        params: list[Any] = []
        if material_family:
            sql += " AND material_family = ?"
            params.append(material_family)
        sql += " ORDER BY score_total DESC, ltm_id ASC"
        rows = self.conn.execute(sql, params).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            vf, vt = r["valid_from"], r["valid_to"]
            if as_of:
                if vf and as_of < vf:
                    continue
                if vt and as_of > vt:
                    continue
            item = dict(r)
            item["evidence"] = json.loads(item.pop("evidence_json"))
            item["action_checklist"] = json.loads(item.pop("action_checklist_json"))
            item["score_breakdown"] = json.loads(item.pop("score_breakdown_json"))
            out.append(item)
        return out

    def stats(self) -> dict[str, int]:
        stm_rows = self.conn.execute("SELECT status, COUNT(*) FROM stm_inbox GROUP BY status").fetchall()
        ltm_rows = self.conn.execute("SELECT status, COUNT(*) FROM ltm_knowledge GROUP BY status").fetchall()
        return {
            **{f"stm_{r[0]}": r[1] for r in stm_rows},
            **{f"ltm_{r[0]}": r[1] for r in ltm_rows},
        }
