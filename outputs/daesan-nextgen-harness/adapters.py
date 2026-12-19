"""Pluggable adapter interfaces for binding TDD & Harness gates to real P1/P3/LLM engines."""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

REPO_ROOT = Path(__file__).resolve().parents[2]
TDD_KIT_DIR = REPO_ROOT / "outputs" / "daesan-nextgen-tdd-kit"
if str(TDD_KIT_DIR) not in sys.path:
    sys.path.insert(0, str(TDD_KIT_DIR))

from contracts import AgentBudget, AgentState, CriticFn, DetectiveFn  # noqa: E402
from reference_engine import AgenticWorkflowRunner, KnowledgeLedger  # noqa: E402
from safety_guard import PrivacyFirewall  # noqa: E402


class SearchLedgerAdapter(Protocol):
    """Target contract that real P1 (Rust/TS) & P3 (SQLite GraphRAG) implementations must satisfy."""

    def upsert_doc(self, doc: dict[str, Any]) -> None: ...
    def delete_doc(self, rel_path: str) -> None: ...
    def move_doc(self, old_rel_path: str, new_rel_path: str) -> None: ...
    def search_hybrid_graph_rrf(
        self,
        query: str,
        as_of: str | None = None,
        vector_ranks: dict[str, int] | None = None,
        expand_hops: int = 1,
        limit: int = 10,
    ) -> list[dict[str, Any]]: ...
    def mine_edge_candidates(self) -> list[dict[str, Any]]: ...


@dataclass
class GuardedCallAudit:
    call_log: list[dict[str, Any]] = field(default_factory=list)


class GuardedWorkflowAdapter:
    """Wraps any detective/critic callables (offline or real LLM) with mandatory privacy + budget guards."""

    def __init__(
        self,
        ledger: KnowledgeLedger,
        detective_fn: DetectiveFn,
        critic_fn: CriticFn,
        firewall: PrivacyFirewall,
        budget: AgentBudget | None = None,
    ) -> None:
        self.ledger = ledger
        self.firewall = firewall
        self.budget = budget or AgentBudget()
        self.audit = GuardedCallAudit()
        self._raw_detective = detective_fn
        self._raw_critic = critic_fn

    def _wrapped_detective(
        self, state: AgentState, bundle: list[dict[str, Any]]
    ) -> tuple[dict[str, Any], int, str]:
        self.firewall.inspect_outbound(json.dumps(bundle, ensure_ascii=False))
        hyp, tokens, family = self._raw_detective(state, bundle)
        self.firewall.inspect_outbound(json.dumps(hyp, ensure_ascii=False))
        self.audit.call_log.append(
            {"role": "detective", "loop": state.loops_used, "tokens": tokens, "family": family}
        )
        return hyp, tokens, family

    def _wrapped_critic(self, state: AgentState) -> tuple[dict[str, Any], int, str]:
        self.firewall.inspect_outbound(json.dumps(state.hypothesis or {}, ensure_ascii=False))
        critique, tokens, family = self._raw_critic(state)
        self.audit.call_log.append(
            {"role": "critic", "loop": state.loops_used, "tokens": tokens, "family": family}
        )
        return critique, tokens, family

    def run(self, state: AgentState, as_of: str = "2026-12-18") -> AgentState:
        runner = AgenticWorkflowRunner(
            ledger=self.ledger,
            detective_fn=self._wrapped_detective,
            critic_fn=self._wrapped_critic,
            private_hits=self.firewall.private_hits,
            budget=self.budget,
        )
        return runner.run_until_interrupt(state, as_of=as_of)
