"""Core domain contracts, 7-relation ontology, and privacy/budget guards."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

# Daesan 7-relation ontology (strict allowlist — no untyped edges allowed)
ALLOWED_RELATIONS = frozenset({
    "causes",             # condition -> defect
    "fails_under",        # material -> failure condition
    "incompatible_with",  # hardware/component incompatibility
    "contradicts",        # myth/claim vs field/manufacturer spec
    "supersedes",         # newer price/spec/ruling replaces older
    "cost_reverses",      # condition flips total cost advantage
    "requires_before",    # prerequisite step before finishing/order
})

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def normalize_rel_path(rel_path: str) -> str:
    """Validate and normalize project-relative wiki document ID."""
    if not rel_path or not isinstance(rel_path, str):
        raise ValueError("doc_id must be a non-empty relative path")
    if "\\" in rel_path or rel_path.startswith("/") or ".." in rel_path.split("/"):
        raise ValueError(f"unsafe relative path: {rel_path!r}")
    if any(ord(ch) < 32 or ch in ("'", '"', "\u200b", "\ufeff") for ch in rel_path):
        raise ValueError(f"disallowed character in doc_id: {rel_path!r}")
    if len(rel_path) > 512:
        raise ValueError("doc_id exceeds 512 chars")
    return rel_path


def validate_iso_date(value: Optional[str], field_name: str) -> Optional[str]:
    if value is None or value == "":
        return None
    if not ISO_DATE_RE.match(value):
        raise ValueError(f"{field_name} must be YYYY-MM-DD, got {value!r}")
    return value


def validate_temporal_range(valid_from: Optional[str], valid_to: Optional[str]) -> None:
    vf = validate_iso_date(valid_from, "valid_from")
    vt = validate_iso_date(valid_to, "valid_to")
    if vf and vt and vf > vt:
        raise ValueError(f"conflicting temporal range: valid_from ({vf}) > valid_to ({vt})")


def validate_relation(relation: str) -> str:
    if relation not in ALLOWED_RELATIONS:
        raise ValueError(f"unsupported ontology relation: {relation!r}")
    return relation


def norm_compact(text: str) -> str:
    return re.sub(r"[^가-힣a-z0-9]", "", (text or "").lower())


def assert_no_private_leak_fullspan(
    prompt_text: str,
    private_hits: dict[str, dict[str, Any]],
    window: int = 10,
) -> None:
    """Block ANY private `w*` substring leak (head, middle, or tail) with zero stride blind spots.

    Fixes the blind spot in `local_check.py` where only `span[:24]` was checked.
    """
    p_norm = norm_compact(prompt_text)
    if len(p_norm) < window:
        return
    prompt_grams = {
        p_norm[i : i + window] for i in range(len(p_norm) - window + 1)
    }
    for key, item in (private_hits or {}).items():
        if not key.startswith("w"):
            continue
        span = norm_compact(str(item.get("span", "")))
        if len(span) < window:
            continue
        for pos in range(len(span) - window + 1):
            probe = span[pos : pos + window]
            if probe in prompt_grams:
                raise ValueError(f"private text leak detected from {key} at offset {pos}")


@dataclass
class AgentBudget:
    max_hops: int = 4
    max_loops: int = 2
    max_tokens: int = 12_000


@dataclass
class AgentState:
    run_id: str
    candidate_pair: dict[str, Any]
    evidence_bundle: list[dict[str, Any]] = field(default_factory=list)
    hypothesis: Optional[dict[str, Any]] = None
    critic_feedback: Optional[dict[str, Any]] = None
    generator_family: str = ""
    critic_family: str = ""
    hops_used: int = 0
    loops_used: int = 0
    tokens_used: int = 0
    status: str = "init"  # init | mining | investigating | critiquing | gated | awaiting_human | approved | held | budget_exceeded
    hold_reasons: list[str] = field(default_factory=list)
    trace: list[str] = field(default_factory=list)
    human_decision: Optional[dict[str, Any]] = None


# Callable protocols for LangGraph-compatible dependency injection
DetectiveFn = Callable[[AgentState, list[dict[str, Any]]], tuple[dict[str, Any], int, str]]
CriticFn = Callable[[AgentState], tuple[dict[str, Any], int, str]]
