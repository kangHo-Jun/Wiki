"""Comprehensive 6-Suite TDD Test Kit for Daesan 20x Knowledge Engine.

Covers:
1. Identity Normalization & Bi-Temporal Knowledge (P1)
2. 7-Relation Ontology & Typed GraphRAG RRF (P3)
3. Zero-LLM Contradiction, Cross-Material & Quantitative Anomaly Mining (10x Core)
4. Full-Span Privacy (`w*`) & Citation Fidelity Guards
5. LangGraph-Compatible Agentic Orchestrator (Loop-back, Budget Cap, Cross-Family, HITL)
6. Owner Feedback Closed-Loop Memory
"""
from __future__ import annotations

import unittest

from contracts import (
    AgentBudget,
    AgentState,
    assert_no_private_leak_fullspan,
    normalize_rel_path,
)
from fixtures import (
    SYNTHETIC_DOCS,
    SYNTHETIC_EDGES,
    SYNTHETIC_ORDER_ANOMALIES,
    SYNTHETIC_PRIVATE_HITS,
)
from reference_engine import AgenticWorkflowRunner, KnowledgeLedger


def build_seeded_ledger() -> KnowledgeLedger:
    ledger = KnowledgeLedger(":memory:")
    for doc in SYNTHETIC_DOCS:
        ledger.upsert_doc(doc)
    for edge in SYNTHETIC_EDGES:
        ledger.add_edge(edge)
    for anomaly in SYNTHETIC_ORDER_ANOMALIES:
        ledger.add_order_anomaly(anomaly)
    return ledger


class TestSuite1_IdentityAndTemporal(unittest.TestCase):
    def setUp(self) -> None:
        self.ledger = build_seeded_ledger()

    def tearDown(self) -> None:
        self.ledger.close()

    def test_duplicate_stems_coexist_without_collision(self) -> None:
        # Both wiki/doors/spec.md and wiki/mdf/spec.md share stem "spec"
        self.assertIsNone(self.ledger.resolve_legacy_stem("spec"))
        # Unique stem still resolves for legacy compatibility
        self.assertEqual(
            self.ledger.resolve_legacy_stem("abs-door-2026"),
            "wiki/prices/abs-door-2026.md",
        )
        res = self.ledger.search_hybrid_graph_rrf("포켓도어", as_of="2026-12-18", expand_hops=0)
        paths = [r["rel_path"] for r in res]
        self.assertIn("wiki/doors/spec.md", paths)
        self.assertNotIn("wiki/mdf/spec.md", paths)

    def test_move_and_delete_preserve_integrity(self) -> None:
        self.ledger.move_doc("wiki/doors/spec.md", "wiki/doors/pocket-rail-spec.md")
        res = self.ledger.search_hybrid_graph_rrf("포켓도어", as_of="2026-12-18", expand_hops=0)
        self.assertEqual(res[0]["rel_path"], "wiki/doors/pocket-rail-spec.md")
        self.ledger.delete_doc("wiki/doors/pocket-rail-spec.md")
        res2 = self.ledger.search_hybrid_graph_rrf("포켓도어", as_of="2026-12-18", expand_hops=0)
        self.assertEqual(res2, [])

    def test_unsafe_paths_are_rejected(self) -> None:
        for bad in ("", "/abs/path.md", "wiki/../secret.md", "wiki\\win.md", "wiki/a'b.md"):
            with self.assertRaises(ValueError):
                normalize_rel_path(bad)

    def test_bitemporal_current_vs_past_ignores_misleading_mtime(self) -> None:
        # 2024 price doc has NEWER mtime & updated_at, but valid_to=2025-12-31 and superseded by 2026
        current = self.ledger.search_hybrid_graph_rrf("ABS 도어 단가", as_of="2026-12-18", expand_hops=0)
        current_paths = [r["rel_path"] for r in current]
        self.assertIn("wiki/prices/abs-door-2026.md", current_paths)
        self.assertNotIn("wiki/prices/abs-door-2024.md", current_paths)

        # Past point-in-time query MUST return 2024 doc and exclude 2026 doc
        past = self.ledger.search_hybrid_graph_rrf("ABS 도어 단가", as_of="2025-06-15", expand_hops=0)
        past_paths = [r["rel_path"] for r in past]
        self.assertIn("wiki/prices/abs-door-2024.md", past_paths)
        self.assertNotIn("wiki/prices/abs-door-2026.md", past_paths)

    def test_conflicting_valid_range_and_cyclic_supersedes_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.ledger.upsert_doc(
                {
                    "rel_path": "wiki/bad-date.md",
                    "title": "잘못된 유효기간",
                    "valid_from": "2026-10-01",
                    "valid_to": "2026-01-01",
                    "body": "날짜 역전",
                }
            )
        # Cyclic supersedes: 2024 -> 2026 -> 2024
        with self.assertRaises(ValueError):
            self.ledger.upsert_doc(
                {
                    "rel_path": "wiki/prices/abs-door-2024.md",
                    "title": "순환 대체",
                    "valid_from": "2024-01-01",
                    "supersedes": "wiki/prices/abs-door-2026.md",
                    "body": "순환 참조 테스트",
                }
            )


class TestSuite2_OntologyAndGraphRAG(unittest.TestCase):
    def setUp(self) -> None:
        self.ledger = build_seeded_ledger()

    def tearDown(self) -> None:
        self.ledger.close()

    def test_untyped_or_unknown_relation_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.ledger.add_edge(
                {
                    "src_doc": "wiki/doors/spec.md",
                    "dst_doc": "wiki/mdf/spec.md",
                    "relation": "related_to",  # Too vague — must be rejected
                }
            )

    def test_typed_graph_expansion_pulls_contradicting_spec_into_rrf(self) -> None:
        # Query only matches the public blog myth ("필름", "완전히"), NOT the spec wording
        no_graph = self.ledger.search_hybrid_graph_rrf(
            "완전히 차단", as_of="2026-12-18", expand_hops=0
        )
        with_graph = self.ledger.search_hybrid_graph_rrf(
            "완전히 차단", as_of="2026-12-18", expand_hops=1
        )
        self.assertNotIn("wiki/mdf/spec.md", [r["rel_path"] for r in no_graph])
        self.assertIn("wiki/mdf/spec.md", [r["rel_path"] for r in with_graph])

    def test_two_hop_expansion_connects_cross_material_prerequisites(self) -> None:
        # Query hits window doc -> 1 hop to pocket door (cost_reverses) -> 2 hop to hinge handing (requires_before)
        res = self.ledger.search_hybrid_graph_rrf(
            "창호 하부", as_of="2026-12-18", expand_hops=2
        )
        paths = [r["rel_path"] for r in res]
        self.assertIn("wiki/doors/spec.md", paths)
        self.assertIn("wiki/field/anon-hinge-handing.md", paths)


class TestSuite3_ContradictionAndGapMining(unittest.TestCase):
    def setUp(self) -> None:
        self.ledger = build_seeded_ledger()

    def tearDown(self) -> None:
        self.ledger.close()

    def test_zero_llm_miner_surfaces_all_four_edge_types(self) -> None:
        mined = self.ledger.mine_edge_candidates()
        kinds = {c["kind"] for c in mined}
        self.assertIn("contradiction", kinds)
        self.assertIn("cross_material_principle", kinds)
        self.assertIn("temporal_reversal", kinds)
        self.assertIn("quantitative_anomaly", kinds)

    def test_contradiction_candidate_links_multiple_distinct_sources(self) -> None:
        mined = self.ledger.mine_edge_candidates()
        contradictions = [c for c in mined if c["kind"] == "contradiction"]
        self.assertEqual(len(contradictions), 1)
        self.assertEqual(len(set(contradictions[0]["docs"])), 2)


class TestSuite4_PrivacyAndAdversarialGuards(unittest.TestCase):
    def test_fullspan_privacy_guard_catches_head_middle_and_tail_leaks(self) -> None:
        # Head leak
        with self.assertRaises(ValueError):
            assert_no_private_leak_fullspan(
                "외부 프롬프트 앞부분일반텍스트가들어가고", SYNTHETIC_PRIVATE_HITS
            )
        # Middle leak (would have been MISSED by span[:24]!)
        with self.assertRaises(ValueError):
            assert_no_private_leak_fullspan(
                "요약 중 시크릿토큰알파가있으며 유출", SYNTHETIC_PRIVATE_HITS
            )
        # Tail leak (would have been MISSED by span[:24]!)
        with self.assertRaises(ValueError):
            assert_no_private_leak_fullspan(
                "끝부분 비공개식별문구오메가테스트가존재", SYNTHETIC_PRIVATE_HITS
            )
        # Safe anonymized text passes
        assert_no_private_leak_fullspan(
            "익명화된 MDF 절단면 수분 침투 패턴 요약", SYNTHETIC_PRIVATE_HITS
        )

    def test_unsupported_citation_and_overgeneralization_are_held(self) -> None:
        ledger = build_seeded_ledger()
        try:
            candidate = [
                c for c in ledger.mine_edge_candidates() if c["kind"] == "contradiction"
            ][0]

            def detective(_s, _b):
                return ({"claim": "모든 MDF 문틀은 100% 하자 발생"}, 500, "openai")

            def strict_critic(_s):
                return (
                    {
                        "needs_more_evidence": False,
                        "citation_supported": False,
                        "overgeneralized": True,
                    },
                    300,
                    "anthropic",
                )

            runner = AgenticWorkflowRunner(ledger, detective, strict_critic)
            state = runner.run_until_interrupt(
                AgentState(run_id="run-citation-hold", candidate_pair=candidate)
            )
            self.assertEqual(state.status, "held")
            self.assertIn("citation_not_supported", state.hold_reasons)
            self.assertIn("overgeneralized_claim", state.hold_reasons)
        finally:
            ledger.close()


class TestSuite5_LangGraphAgenticWorkflow(unittest.TestCase):
    def setUp(self) -> None:
        self.ledger = build_seeded_ledger()
        self.candidate = [
            c for c in self.ledger.mine_edge_candidates() if c["kind"] == "contradiction"
        ][0]

    def tearDown(self) -> None:
        self.ledger.close()

    def test_happy_path_loopback_then_hitl_interrupt_and_resume(self) -> None:
        # Critic rejects on loop 0 (needs_more_evidence=True), passes on loop 1
        def detective(_state: AgentState, bundle: list[dict]) -> tuple[dict, int, str]:
            return (
                {
                    "claim": "필름 마감만으로 MDF 욕실 문틀 방수는 보장되지 않는다",
                    "evidence_paths": [b["rel_path"] for b in bundle],
                },
                800,
                "openai",
            )

        def critic(state: AgentState) -> tuple[dict, int, str]:
            if state.loops_used == 0:
                return ({"needs_more_evidence": True, "reason": "시방 근거 보강 필요"}, 400, "anthropic")
            return (
                {
                    "needs_more_evidence": False,
                    "citation_supported": True,
                    "overgeneralized": False,
                },
                400,
                "anthropic",
            )

        runner = AgenticWorkflowRunner(
            self.ledger, detective, critic, private_hits=SYNTHETIC_PRIVATE_HITS
        )
        state = runner.run_until_interrupt(
            AgentState(run_id="run-happy-1", candidate_pair=self.candidate)
        )
        self.assertEqual(state.status, "awaiting_human")
        self.assertEqual(state.loops_used, 1)
        self.assertIn("edge:loop_back_to_detective", state.trace)

        # Resume after owner approval
        resumed = runner.resume_with_human_decision("run-happy-1", "approve", "발주 판단에 직결됨")
        self.assertEqual(resumed.status, "approved")

    def test_same_model_family_critic_is_blocked(self) -> None:
        def detective(_s, _b):
            return ({"claim": "테스트 가설"}, 500, "openai")

        def same_family_critic(_s):
            return (
                {"needs_more_evidence": False, "citation_supported": True, "overgeneralized": False},
                300,
                "openai",  # Same family as generator!
            )

        runner = AgenticWorkflowRunner(self.ledger, detective, same_family_critic)
        state = runner.run_until_interrupt(
            AgentState(run_id="run-same-fam", candidate_pair=self.candidate)
        )
        self.assertEqual(state.status, "held")
        self.assertIn("same_model_family_critic", state.hold_reasons)

    def test_runaway_agent_loop_stopped_by_budget_cap(self) -> None:
        def detective(_s, _b):
            return ({"claim": "반복 가설"}, 500, "openai")

        def endless_critic(_s):
            return ({"needs_more_evidence": True}, 300, "anthropic")

        runner = AgenticWorkflowRunner(
            self.ledger, detective, endless_critic, budget=AgentBudget(max_loops=2, max_hops=5)
        )
        state = runner.run_until_interrupt(
            AgentState(run_id="run-loop-cap", candidate_pair=self.candidate)
        )
        self.assertEqual(state.status, "budget_exceeded")
        self.assertEqual(state.loops_used, 2)

    def test_private_leak_in_hypothesis_aborts_before_critic(self) -> None:
        def leaky_detective(_s, _b):
            return (
                {"claim": "유출 테스트 시크릿토큰알파가있으며 포함"},
                500,
                "openai",
            )

        def critic(_s):
            raise AssertionError("critic must never be called after privacy leak")

        runner = AgenticWorkflowRunner(
            self.ledger, leaky_detective, critic, private_hits=SYNTHETIC_PRIVATE_HITS
        )
        with self.assertRaises(ValueError):
            runner.run_until_interrupt(
                AgentState(run_id="run-leak", candidate_pair=self.candidate)
            )

    def test_token_budget_exceeded_stops_before_critic(self) -> None:
        def heavy_detective(_s, _b):
            return ({"claim": "대용량 토큰 소모 가설"}, 15_000, "openai")

        def critic(_s):
            raise AssertionError("critic must not run after token budget is exceeded")

        runner = AgenticWorkflowRunner(
            self.ledger, heavy_detective, critic, budget=AgentBudget(max_tokens=12_000)
        )
        state = runner.run_until_interrupt(
            AgentState(run_id="run-token-cap", candidate_pair=self.candidate)
        )
        self.assertEqual(state.status, "budget_exceeded")
        self.assertIn("token_budget_exceeded", state.hold_reasons)


class TestSuite6_OwnerFeedbackMemory(unittest.TestCase):
    def setUp(self) -> None:
        self.ledger = build_seeded_ledger()

    def tearDown(self) -> None:
        self.ledger.close()

    def test_owner_rejection_suppresses_out_of_scope_material_and_approval_boosts_core(self) -> None:
        before = {
            (c["material"], c["principle_tag"]): c["priority_score"]
            for c in self.ledger.mine_edge_candidates()
        }
        # Owner rejects non-core material and approves core door-hardware handing issue
        self.ledger.record_owner_feedback("material", "투습방수지", "reject", "우리 품목 아님")
        self.ledger.record_owner_feedback("material", "경첩", "approve", "발주 판단 핵심")

        after = {
            (c["material"], c["principle_tag"]): c["priority_score"]
            for c in self.ledger.mine_edge_candidates()
        }
        self.assertLess(after[("투습방수지", "UV_EXPOSURE")], before[("투습방수지", "UV_EXPOSURE")])
        self.assertGreater(after[("경첩", "HANDING_REORDER")], before[("경첩", "HANDING_REORDER")])


class TestSuite7_GypsumRealKnowledgeBenchmark(unittest.TestCase):
    """Real-domain Gypsum Board (석고보드) knowledge extraction & Current vs New benchmark."""

    def setUp(self) -> None:
        from gypsum_benchmark import build_gypsum_ledger

        self.ledger = build_gypsum_ledger()

    def tearDown(self) -> None:
        self.ledger.close()

    def test_gypsum_zero_llm_miner_extracts_three_real_contradictions_and_temporal(self) -> None:
        mined = self.ledger.mine_edge_candidates()
        contradictions = [c for c in mined if c["kind"] == "contradiction"]
        tags = {c["principle_tag"] for c in contradictions}
        self.assertEqual(len(contradictions), 3)
        self.assertEqual(
            tags,
            {
                "단품성능_시스템성능_혼동",
                "속건성_마감안정성_혼동",
                "증상보수_구조원인_혼동",
            },
        )
        # Current price search excludes superseded 2024 price despite newer mtime
        cur_prices = self.ledger.search_hybrid_graph_rrf(
            "석고보드 번들 단가표", as_of="2026-12-18", expand_hops=0
        )
        cur_paths = [r["rel_path"] for r in cur_prices]
        self.assertIn("wiki/gypsum/prices/gypsum-unit-2026.md", cur_paths)
        self.assertNotIn("wiki/gypsum/prices/gypsum-unit-2024.md", cur_paths)

    def test_gypsum_graphrag_pulls_system_waterproofing_and_sku_limits(self) -> None:
        # Query hits myth wording ("곰팡이가") which does NOT appear in G-E01/G-E02
        no_graph = self.ledger.search_hybrid_graph_rrf(
            "곰팡이가", as_of="2026-12-18", expand_hops=0
        )
        with_graph = self.ledger.search_hybrid_graph_rrf(
            "곰팡이가", as_of="2026-12-18", expand_hops=2
        )
        no_graph_paths = [r["rel_path"] for r in no_graph]
        with_graph_paths = [r["rel_path"] for r in with_graph]

        self.assertNotIn("wiki/gypsum/specs/knauf-catalog-g-e01.md", no_graph_paths)
        self.assertIn("wiki/gypsum/specs/knauf-catalog-g-e01.md", with_graph_paths)
        self.assertIn("wiki/gypsum/specs/knauf-wr-95-g-e02.md", with_graph_paths)

    def test_new_engine_beats_current_baseline_on_gypsum_refinement_rubric(self) -> None:
        from gypsum_benchmark import compare_current_vs_new

        report = compare_current_vs_new()
        self.assertEqual(len(report["new_outputs"]), 3)
        self.assertGreaterEqual(report["new_avg"], 95.0)
        self.assertLessEqual(report["current_avg"], 50.0)
        self.assertGreaterEqual(report["delta"], 45.0)

        # Every new insight must outperform every legacy output
        max_legacy_total = max(s["total"] for s in report["current_scores"])
        for sc in report["new_scores"]:
            self.assertGreater(sc["total"], max_legacy_total)
            self.assertEqual(sc["breakdown"]["cross_source"], 20)
            self.assertEqual(sc["breakdown"]["counter_edge"], 20)
            self.assertEqual(sc["breakdown"]["boundary_guard"], 20)

    def test_gypsum_cross_brand_overgeneralization_is_held_by_critic(self) -> None:
        cand = [
            c
            for c in self.ledger.mine_edge_candidates()
            if c["principle_tag"] == "단품성능_시스템성능_혼동"
        ][0]

        def overclaiming_detective(_s, _b):
            return (
                {
                    "claim": "Knauf 아쿠아락E 시공조건은 국내 자이·KCC 모든 방수석고보드에 동일 적용된다.",
                    "boundary_conditions": [],  # Missing product/country boundary!
                },
                600,
                "openai",
            )

        def strict_critic(state: AgentState):
            hyp = state.hypothesis or {}
            has_bounds = len(hyp.get("boundary_conditions", [])) >= 1
            return (
                {
                    "needs_more_evidence": False,
                    "citation_supported": True,
                    "overgeneralized": not has_bounds,
                },
                300,
                "anthropic",
            )

        runner = AgenticWorkflowRunner(self.ledger, overclaiming_detective, strict_critic)
        state = runner.run_until_interrupt(
            AgentState(run_id="gypsum-overclaim", candidate_pair=cand)
        )
        self.assertEqual(state.status, "held")
        self.assertIn("overgeneralized_claim", state.hold_reasons)


if __name__ == "__main__":
    unittest.main(verbosity=2)
