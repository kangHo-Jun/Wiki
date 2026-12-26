"""Isolated Markdown + SQLite project sandbox provisioner for P1/P3/20x verification."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
TDD_KIT_DIR = REPO_ROOT / "outputs" / "daesan-nextgen-tdd-kit"
if str(TDD_KIT_DIR) not in sys.path:
    sys.path.insert(0, str(TDD_KIT_DIR))

from fixtures import SYNTHETIC_DOCS, SYNTHETIC_EDGES, SYNTHETIC_ORDER_ANOMALIES  # noqa: E402
from gypsum_benchmark import GYPSUM_PUBLIC_DOCS, GYPSUM_TYPED_EDGES  # noqa: E402
from reference_engine import KnowledgeLedger  # noqa: E402
from safety_guard import assert_isolated_path  # noqa: E402

SANDBOX_BASE = REPO_ROOT / "outputs" / "daesan-nextgen-harness" / "sandboxes"


def _render_markdown(doc: dict[str, Any]) -> str:
    """Render a wiki Markdown file with YAML frontmatter for real P1 Rust/TS indexer tests."""
    fm_lines = ["---"]
    for key in (
        "title",
        "page_type",
        "source_scope",
        "material",
        "valid_from",
        "valid_to",
        "updated_at",
        "supersedes",
    ):
        val = doc.get(key)
        if val is not None and val != "":
            fm_lines.append(f"{key}: {val}")
    fm_lines.append("---")
    fm_lines.append("")
    fm_lines.append(f"# {doc['title']}")
    fm_lines.append("")
    fm_lines.append(doc["body"])
    fm_lines.append("")
    return "\n".join(fm_lines)


class IsolatedProjectSandbox:
    """Creates an isolated project with real Markdown files, misleading mtimes, and SQLite ledger."""

    def __init__(self, run_id: str, keep: bool = False) -> None:
        self.run_id = run_id
        self.keep = keep
        self.root = assert_isolated_path(SANDBOX_BASE / run_id)
        self.db_path = self.root / ".llm-wiki" / "nextgen-ledger.sqlite"
        self.ledger: KnowledgeLedger | None = None

    def provision(self) -> dict[str, Any]:
        if self.root.exists():
            shutil.rmtree(self.root)
        (self.root / ".llm-wiki").mkdir(parents=True, exist_ok=True)
        (self.root / "wiki").mkdir(parents=True, exist_ok=True)

        all_docs = [*SYNTHETIC_DOCS, *GYPSUM_PUBLIC_DOCS]
        all_edges = [*SYNTHETIC_EDGES, *GYPSUM_TYPED_EDGES]

        written_files = 0
        for doc in all_docs:
            file_path = assert_isolated_path(self.root / doc["rel_path"])
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_text(_render_markdown(doc), encoding="utf-8")
            # Apply exact fixture mtime_ns so real P1 indexers face the misleading-mtime trap
            mtime_ns = int(doc.get("mtime_ns", 0))
            if mtime_ns > 0:
                os.utime(file_path, ns=(mtime_ns, mtime_ns))
            written_files += 1

        self.ledger = KnowledgeLedger(self.db_path)
        for doc in all_docs:
            self.ledger.upsert_doc(doc)
        for edge in all_edges:
            self.ledger.add_edge(edge)
        for anomaly in SYNTHETIC_ORDER_ANOMALIES:
            self.ledger.add_order_anomaly(anomaly)

        return {
            "sandbox_root": str(self.root),
            "db_path": str(self.db_path),
            "markdown_files_written": written_files,
            "typed_edges_seeded": len(all_edges),
            "order_anomalies_seeded": len(SYNTHETIC_ORDER_ANOMALIES),
        }

    def cleanup(self) -> None:
        if self.ledger is not None:
            self.ledger.close()
            self.ledger = None
        if not self.keep and self.root.exists():
            shutil.rmtree(self.root)

    def __enter__(self) -> IsolatedProjectSandbox:
        self.provision()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.cleanup()
