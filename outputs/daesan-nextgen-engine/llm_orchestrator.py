"""Pluggable 2-Model Cross-Family Autonomous Agentic Orchestrator (LangGraph-Compatible StateGraph).

Supports:
  - Offline deterministic autonomous mode (default for fast, reproducible TDD/CI)
  - Live 2-model cross-family CLI providers:
      * Detective: Claude CLI (/usr/local/bin/claude, family='anthropic')
      * Critic:    Codex CLI  (/usr/local/bin/codex,  family='openai')
  - Mandatory safety gates on every transition:
      * Full-span 10-char privacy leak firewall (assert_no_private_leak_fullspan)
      * Strict cross-family enforcement (detective_family != critic_family)
      * Token / loop / hop budget hard caps
      * Semantic claim<->quote entailment + exaggeration guard + novelty/duplicate check
      * Human-in-the-Loop interrupt before final LTM promotion
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Protocol

REPO_ROOT = Path(__file__).resolve().parents[2]
ENGINE_DIR = Path(__file__).resolve().parent
TDD_KIT_DIR = REPO_ROOT / "outputs" / "daesan-nextgen-tdd-kit"
HARNESS_DIR = REPO_ROOT / "outputs" / "daesan-nextgen-harness"
for p in (str(ENGINE_DIR), str(TDD_KIT_DIR), str(HARNESS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from contracts import AgentBudget, AgentState, assert_no_private_leak_fullspan  # noqa: E402
from p2_p5_pipeline import score_secondary_knowledge  # noqa: E402
from p3_graph_rag import TypedGraphRAGEngine  # noqa: E402
from semantic_verifier import compute_candidate_content_hash  # noqa: E402

HARD_REJECT_KEYWORDS = (
    "private text leak",
    "exaggeration",
    "ungrounded quote",
    "ungrounded numeric",
    "comparator direction mismatch",
    "negation polarity reversal",
    "unsupported domain",
    "semantic mismatch",
    "insufficient claim-to-quote",
    "duplicate/low-novelty",
    "approval invalidated",
)


class LLMProvider(Protocol):
    family: str

    def generate_json(self, system_prompt: str, user_prompt: str) -> tuple[dict[str, Any], int]: ...


class ClaudeCliProvider:
    """Live Anthropic Detective provider via local Claude CLI (public data ONLY)."""

    family = "anthropic"

    def __init__(self, binary: Optional[str] = None, timeout_sec: int = 45) -> None:
        self.binary = binary or shutil.which("claude") or "/usr/local/bin/claude"
        self.timeout_sec = timeout_sec

    def is_available(self) -> bool:
        return bool(self.binary and Path(self.binary).exists())

    def generate_json(self, system_prompt: str, user_prompt: str) -> tuple[dict[str, Any], int]:
        prompt = f"{system_prompt}\n\nReturn valid JSON only.\n\n{user_prompt}"
        proc = subprocess.run(
            [self.binary, "-p", prompt, "--output-format", "text"],
            capture_output=True,
            text=True,
            timeout=self.timeout_sec,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"claude cli failed (rc={proc.returncode}): {proc.stderr.strip()[:200]}")
        raw = proc.stdout.strip()
        start, end = raw.find("{"), raw.rfind("}")
        if start == -1 or end == -1:
            raise ValueError("claude cli did not return JSON object")
        parsed = json.loads(raw[start : end + 1])
        est_tokens = max(120, (len(prompt) + len(raw)) // 4)
        return parsed, est_tokens


class CodexCliProvider:
    """Live OpenAI Critic provider via local Codex CLI (public data ONLY)."""

    family = "openai"

    def __init__(self, binary: Optional[str] = None, timeout_sec: int = 45) -> None:
        self.binary = binary or shutil.which("codex") or "/usr/local/bin/codex"
        self.timeout_sec = timeout_sec

    def is_available(self) -> bool:
        return bool(self.binary and Path(self.binary).exists())

    def generate_json(self, system_prompt: str, user_prompt: str) -> tuple[dict[str, Any], int]:
        prompt = f"{system_prompt}\n\nReturn valid JSON only.\n\n{user_prompt}"
        proc = subprocess.run(
            [self.binary, "exec", prompt],
            capture_output=True,
            text=True,
            timeout=self.timeout_sec,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"codex cli failed (rc={proc.returncode}): {proc.stderr.strip()[:200]}")
        raw = proc.stdout.strip()
        start, end = raw.find("{"), raw.rfind("}")
        if start == -1 or end == -1:
            raise ValueError("codex cli did not return JSON object")
        parsed = json.loads(raw[start : end + 1])
        est_tokens = max(120, (len(prompt) + len(raw)) // 4)
        return parsed, est_tokens


class OfflineDetectiveProvider:
    """Deterministic Detective provider (family='anthropic-offline') for fast, zero-cost TDD/CI."""

    family = "anthropic-offline"

    def generate_json(self, system_prompt: str, user_prompt: str) -> tuple[dict[str, Any], int]:
        payload = json.loads(user_prompt)
        cand = payload["candidate"]
        return cand, 420


class OfflineCriticProvider:
    """Deterministic Adversarial Critic (family='openai-offline') checking semantic grounding, hype, novelty, and scope."""

    family = "openai-offline"

    def __init__(
        self,
        graph: TypedGraphRAGEngine,
        existing_published_texts: Optional[list[str]] = None,
    ) -> None:
        self.graph = graph
        self.existing_published_texts = existing_published_texts if existing_published_texts is not None else []

    def generate_json(self, system_prompt: str, user_prompt: str) -> tuple[dict[str, Any], int]:
        payload = json.loads(user_prompt)
        hyp = payload["hypothesis"]
        eval_res = score_secondary_knowledge(
            hyp,
            graph=self.graph,
            existing_published_texts=self.existing_published_texts,
        )
        return (
            {
                "approved": eval_res["approved"],
                "score": eval_res["total_score"],
                "breakdown": eval_res["breakdown"],
                "semantic_audit": eval_res["semantic_audit"],
                "issues": eval_res["hold_reasons"],
            },
            310,
        )


@dataclass
class OrchestratorResult:
    state: AgentState
    eval_score: float = 0.0
    eval_breakdown: dict[str, float] = field(default_factory=dict)
    semantic_audit: dict[str, Any] = field(default_factory=dict)
    reviewed_content_hash: str = ""
    approved_content_hash: str = ""


class AutonomousDiscoveryGraph:
    """LangGraph-compatible StateGraph: Detective -> Cross-Family Critic -> Hard Gates -> HITL."""

    def __init__(
        self,
        graph: TypedGraphRAGEngine,
        detective: LLMProvider,
        critic: LLMProvider,
        private_hits: Optional[dict[str, dict[str, Any]]] = None,
        budget: Optional[AgentBudget] = None,
        existing_published_texts: Optional[list[str]] = None,
    ) -> None:
        if detective.family == critic.family:
            raise ValueError(
                f"cross-family separation required: detective and critic share family {detective.family!r}"
            )
        self.graph = graph
        self.detective = detective
        self.critic = critic
        self.private_hits = private_hits or {}
        self.budget = budget or AgentBudget(max_hops=4, max_loops=2, max_tokens=12_000)
        self.existing_published_texts = existing_published_texts if existing_published_texts is not None else []

    def run_candidate(self, run_id: str, candidate: dict[str, Any]) -> OrchestratorResult:
        state = AgentState(
            run_id=run_id,
            candidate_pair={"material_family": candidate.get("material_family", ""), "title": candidate.get("title", "")},
            generator_family=self.detective.family,
            critic_family=self.critic.family,
        )
        state.trace.append("node:privacy_precheck")
        try:
            assert_no_private_leak_fullspan(
                json.dumps(candidate, ensure_ascii=False), self.private_hits, window=10
            )
        except ValueError as exc:
            state.status = "held"
            state.hold_reasons.append(str(exc))
            return OrchestratorResult(state=state)

        for loop in range(1, self.budget.max_loops + 1):
            state.loops_used = loop
            state.status = "investigating"
            state.trace.append(f"node:detective(loop={loop})")
            hyp, det_tokens = self.detective.generate_json(
                "Synthesize grounded secondary building-material knowledge.",
                json.dumps({"candidate": candidate}, ensure_ascii=False),
            )
            state.tokens_used += det_tokens
            state.hypothesis = hyp
            if state.tokens_used > self.budget.max_tokens:
                state.status = "budget_exceeded"
                state.hold_reasons.append("token budget exceeded")
                return OrchestratorResult(state=state)

            try:
                assert_no_private_leak_fullspan(
                    json.dumps(hyp, ensure_ascii=False), self.private_hits, window=10
                )
            except ValueError as exc:
                state.status = "held"
                state.hold_reasons.append(str(exc))
                return OrchestratorResult(state=state)

            state.status = "critiquing"
            state.trace.append(f"node:critic(loop={loop})")
            critique, crit_tokens = self.critic.generate_json(
                "Audit hypothesis for semantic claim-quote entailment, exaggeration, novelty, and scope limits.",
                json.dumps({"hypothesis": hyp}, ensure_ascii=False),
            )
            state.tokens_used += crit_tokens
            state.critic_feedback = critique
            if state.tokens_used > self.budget.max_tokens:
                state.status = "budget_exceeded"
                state.hold_reasons.append("token budget exceeded")
                return OrchestratorResult(state=state)

            # Independent hard gate verification (never blindly trust critic)
            hard_eval = score_secondary_knowledge(
                hyp,
                graph=self.graph,
                private_hits=self.private_hits,
                existing_published_texts=self.existing_published_texts,
            )
            if critique.get("approved") and hard_eval["approved"]:
                state.status = "awaiting_human"
                state.trace.append("node:hitl_interrupt")
                return OrchestratorResult(
                    state=state,
                    eval_score=hard_eval["total_score"],
                    eval_breakdown=hard_eval["breakdown"],
                    semantic_audit=hard_eval["semantic_audit"],
                    reviewed_content_hash=compute_candidate_content_hash(hyp),
                )

            state.hold_reasons = list(dict.fromkeys(hard_eval["hold_reasons"] + critique.get("issues", [])))
            if any(
                k in reason
                for reason in state.hold_reasons
                for k in HARD_REJECT_KEYWORDS
            ):
                state.status = "held"
                state.trace.append("node:hard_gate_reject")
                return OrchestratorResult(
                    state=state,
                    eval_score=hard_eval["total_score"],
                    eval_breakdown=hard_eval["breakdown"],
                    semantic_audit=hard_eval["semantic_audit"],
                )

        state.status = "held"
        state.trace.append("node:max_loops_held")
        return OrchestratorResult(state=state)

    def resume_human_decision(
        self,
        res: OrchestratorResult,
        approved: bool,
        reviewer_note: str = "",
        expected_content_hash: Optional[str] = None,
    ) -> OrchestratorResult:
        if not isinstance(approved, bool):
            raise TypeError(
                f"approved must be a strict bool (True/False), got {type(approved).__name__}: {approved!r}"
            )
        if res.state.status != "awaiting_human":
            raise ValueError(f"cannot resume from status {res.state.status!r}")
        current_hash = compute_candidate_content_hash(res.state.hypothesis or {})
        if res.reviewed_content_hash and current_hash != res.reviewed_content_hash:
            res.state.status = "held"
            res.state.human_decision = {
                "approved": False,
                "invalidated": True,
                "note": "content mutated before human decision",
            }
            res.state.hold_reasons.append("approval invalidated: candidate content mutated after evaluation")
            res.state.trace.append("node:approval_invalidated")
            return res
        if expected_content_hash is not None and current_hash != expected_content_hash:
            res.state.status = "held"
            res.state.human_decision = {
                "approved": False,
                "invalidated": True,
                "note": "expected content hash mismatch",
            }
            res.state.hold_reasons.append("approval invalidated: expected content hash mismatch")
            res.state.trace.append("node:approval_invalidated")
            return res

        res.state.human_decision = {
            "approved": approved,
            "note": reviewer_note,
            "content_hash": current_hash,
            "invalidated": False,
        }
        res.approved_content_hash = current_hash if approved else ""
        res.state.status = "approved" if approved else "held"
        res.state.trace.append(f"node:human_{res.state.status}")
        if not approved:
            res.state.hold_reasons.append(f"human rejected: {reviewer_note}")
        return res

    def assert_approval_valid(self, res: OrchestratorResult) -> bool:
        """Verify that an approved candidate has NOT been mutated after human approval."""
        if res.state.status != "approved" or not res.approved_content_hash:
            return False
        current_hash = compute_candidate_content_hash(res.state.hypothesis or {})
        if current_hash != res.approved_content_hash:
            res.state.status = "held"
            if isinstance(res.state.human_decision, dict):
                res.state.human_decision["approved"] = False
                res.state.human_decision["invalidated"] = True
            res.approved_content_hash = ""
            res.state.hold_reasons.append(
                "approval invalidated: candidate content changed after human approval"
            )
            res.state.trace.append("node:post_approval_invalidated")
            return False
        return True
