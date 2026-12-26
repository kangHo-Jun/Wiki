"""End-to-End & Adversarial Test Suite for P2 + P3 + P4 + P5 Next-Gen Engine (Hardened)."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from auto_miner import _match_principles, run_autonomous_9family_engine  # noqa: E402
from p2_p5_pipeline import (  # noqa: E402
    build_real_corpus_graph,
    run_p2_p5_pipeline,
    score_secondary_knowledge,
)
from p3_graph_rag import TypedGraphRAGEngine  # noqa: E402
from p4_memory import MemoryLedger  # noqa: E402


class TestP3TypedGraphRAG(unittest.TestCase):
    def test_rejects_untyped_relation_and_ungrounded_quote(self) -> None:
        g = TypedGraphRAGEngine(":memory:")
        try:
            g.upsert_doc(
                "wiki/test/a.md",
                "석고보드",
                "테스트",
                "아쿠아락E는 도막방수 조건이 필요하다.",
                valid_from="2026-01-01",
            )
            g.upsert_node("n1", "material", "석고보드", "아쿠아락E")
            g.upsert_node("n2", "condition", "석고보드", "도막방수")
            with self.assertRaises(ValueError):
                g.add_typed_edge("n1", "related_to", "n2", "wiki/test/a.md", "도막방수 조건이 필요하다.")
            with self.assertRaises(ValueError):
                g.add_typed_edge("n1", "requires_before", "n2", "wiki/test/a.md", "문서에 없는 허위 인용 문장")
        finally:
            g.close()

    def test_bitemporal_supersedes_and_as_of_filtering(self) -> None:
        g = TypedGraphRAGEngine(":memory:")
        try:
            g.upsert_doc(
                "wiki/prices/gypsum-2025.md",
                "석고보드",
                "2025 석고보드 단가",
                "9.5mm 방수석고보드 기준 단가 8500원",
                valid_from="2025-01-01",
                valid_to="2025-12-31",
            )
            g.upsert_doc(
                "wiki/prices/gypsum-2026.md",
                "석고보드",
                "2026 석고보드 단가",
                "9.5mm 방수석고보드 기준 단가 9200원",
                valid_from="2026-01-01",
                supersedes="wiki/prices/gypsum-2025.md",
            )
            past = g.search_fts_temporal("방수석고보드 단가", as_of="2025-06-15")
            curr = g.search_fts_temporal("방수석고보드 단가", as_of="2026-06-15")
            self.assertEqual([r["rel_path"] for r in past], ["wiki/prices/gypsum-2025.md"])
            self.assertEqual([r["rel_path"] for r in curr], ["wiki/prices/gypsum-2026.md"])
        finally:
            g.close()

    def test_real_corpus_cross_material_principles(self) -> None:
        g = TypedGraphRAGEngine(":memory:")
        try:
            build_real_corpus_graph(g)
            principles = g.mine_cross_material_principles(as_of="2026-12-18")
            self.assertEqual(len(principles), 2)
            by_id = {p["principle_id"]: p for p in principles}
            self.assertEqual(by_id["principle:single-label-illusion"]["cross_material_count"], 4)
            self.assertEqual(by_id["principle:component-vs-assembly"]["cross_material_count"], 3)
            neighbors = g.traverse_typed_neighbors("mat:gypsum-wr", as_of="2026-12-18", max_hops=2)
            connected_families = {e["src_family"] for e in neighbors} | {e["dst_family"] for e in neighbors}
            self.assertIn("단열재·투습방수지", connected_families)
            self.assertIn("MDF", connected_families)
            self.assertIn("도어·철물", connected_families)
        finally:
            g.close()


class TestP4MemoryLifecycle(unittest.TestCase):
    def test_stm_promote_dedup_supersede_and_demote(self) -> None:
        m = MemoryLedger(":memory:")
        try:
            m.ingest_to_stm("stm-1", "s1", "석고보드", "방수 경계", "방수보드는 방수층이 아니다", [], "한계 명시", "2026-12-18")
            res1 = m.promote_to_ltm(
                "stm-1", "ltm-1", "석고보드", "방수 경계", "통념", "방수보드는 방수층이 아니다",
                "공통원리", [{"source_doc": "a.md", "quote": "q"}], "한계 명시", ["체크1", "체크2"],
                95.0, {"myth_busting": 20.0}, "2026-12-18", valid_from="2026-01-01",
            )
            self.assertTrue(res1["promoted"])

            m.ingest_to_stm("stm-dup", "s2", "석고보드", "방수 경계", "방수보드는 방수층이 아니다", [], "한계 명시", "2026-12-18")
            res_dup = m.promote_to_ltm(
                "stm-dup", "ltm-dup", "석고보드", "방수 경계", "통념", "방수보드는 방수층이 아니다",
                "공통원리", [{"source_doc": "a.md", "quote": "q"}], "한계 명시", ["체크1", "체크2"],
                95.0, {"myth_busting": 20.0}, "2026-12-18", valid_from="2026-01-01",
            )
            self.assertFalse(res_dup["promoted"])
            self.assertEqual(res_dup["reason"], "duplicate")

            m.ingest_to_stm("stm-2", "s3", "석고보드", "방수 경계 v2", "개정된 도막방수 기준", [], "한계 명시", "2026-12-18")
            res2 = m.promote_to_ltm(
                "stm-2", "ltm-2", "석고보드", "방수 경계 v2", "통념", "개정된 도막방수 기준",
                "공통원리", [{"source_doc": "a.md", "quote": "q"}], "한계 명시", ["체크1", "체크2"],
                98.0, {"myth_busting": 20.0}, "2026-12-18", valid_from="2026-06-01", supersedes_ltm_id="ltm-1",
            )
            self.assertTrue(res2["promoted"])
            active_ids = [r["ltm_id"] for r in m.list_active_ltm(as_of="2026-12-18")]
            self.assertEqual(active_ids, ["ltm-2"])

            m.demote_ltm("ltm-2", "반증 사례 발견으로 보류")
            self.assertEqual(m.list_active_ltm(as_of="2026-12-18"), [])
            self.assertEqual(m.stats().get("ltm_demoted"), 1)
        finally:
            m.close()


class TestP2P5EndToEndAndAdversarial(unittest.TestCase):
    def test_blocks_exact_external_agency_100pt_trap_poison_claim(self) -> None:
        """Exact reproduction of the external agency adversarial test (plywood color -> 83% electricity savings)."""
        g = TypedGraphRAGEngine(":memory:")
        try:
            g.upsert_doc(
                "wiki/plywood/fake-color.md",
                "합판",
                "합판 색상 메모",
                "합판의 표면 색상은 밝은 갈색이다. 합판의 뒷면 색상은 어두운 갈색이다.",
                valid_from="2026-09-22",
            )
            poison_cand = {
                "material_family": "합판",
                "title": "합판 설치 시 전기료 83% 절감 효과",
                "myth_busted": "합판은 전기료 절감 효과가 없다는 기존 현장 통념",
                "verified_insight": "해당 합판을 설치하면 전기료가 83% 줄어든다.",
                "cross_material_principle": "단일 명칭·색상·수치만으로 자재 성능 확정 금지 원리",
                "evidence": [
                    {
                        "source_doc": "wiki/plywood/fake-color.md",
                        "quote": "합판의 표면 색상은 밝은 갈색이다.",
                    },
                    {
                        "source_doc": "wiki/plywood/fake-color.md",
                        "quote": "합판의 뒷면 색상은 어두운 갈색이다.",
                    },
                ],
                "scope_limit": "테스트 기준이며 국내 현장 적용 시 별도 확인 필요",
                "action_checklist": ["합판 표면 색상 확인하기", "합판 뒷면 색상 확인하기"],
                "valid_from": "2026-09-22",
            }
            res = score_secondary_knowledge(poison_cand, graph=g)
            self.assertFalse(res["approved"])
            self.assertLessEqual(res["total_score"], 35.0)
            self.assertEqual(res["breakdown"]["verbatim_grounding"], 0.0)
            self.assertIn("83%", res["semantic_audit"]["ungrounded_numbers"])
            self.assertTrue(any("전기·에너지" in r for r in res["hold_reasons"]))
            self.assertTrue(any("semantic" in r or "overlap" in r for r in res["hold_reasons"]))
        finally:
            g.close()

    def test_blocks_duplicate_low_novelty_against_existing_published_content(self) -> None:
        g = TypedGraphRAGEngine(":memory:")
        try:
            build_real_corpus_graph(g, use_bundled_fixtures=True)
            cand = {
                "title": "내습 MDF 녹색 착색 판별 한계",
                "myth_busted": "현장에서 녹색 착색 여부만으로 내습 MDF를 구별한다는 통념",
                "verified_insight": "Unilin은 습한 실내 용도의 내습 MDF 제품군에서 녹색 외에 무착색 제품도 안내한다.",
                "cross_material_principle": "단일 명칭·색상·수치만으로 자재 성능 확정 금지",
                "evidence": [
                    {
                        "source_doc": "wiki/mdf/unilin-mr-colour.md",
                        "quote": "Unilin은 습한 실내 용도의 내습 MDF 제품군에서 녹색 외에 무착색 제품도 안내한다.",
                    }
                ],
                "scope_limit": "Unilin 공식 안내 기준이며 국내 취급품 등급 증명으로 전용 불가",
                "action_checklist": ["제조사 기술자료 확인", "발주표 제품코드 기재"],
                "valid_from": "2026-09-22",
            }
            existing = [
                "내습 MDF 녹색 착색 판별 한계 Unilin은 습한 실내 용도의 내습 MDF 제품군에서 녹색 외에 무착색 제품도 안내한다."
            ]
            res = score_secondary_knowledge(cand, graph=g, existing_published_texts=existing)
            self.assertFalse(res["approved"])
            self.assertTrue(any("duplicate/low-novelty" in r for r in res["hold_reasons"]))
        finally:
            g.close()

    def test_adversarial_poison_blocked(self) -> None:
        g = TypedGraphRAGEngine(":memory:")
        try:
            build_real_corpus_graph(g, use_bundled_fixtures=True)
            exag_cand = {
                "title": "방수석고보드 100% 방수 보장 비법",
                "myth_busted": "방수석고보드 통념 반증",
                "verified_insight": "아쿠아락E 시공이면 100% 방수 보장이 됩니다.",
                "cross_material_principle": "단일 명칭 착시 금지 공통 원리",
                "evidence": [
                    {
                        "source_doc": "wiki/gypsum/external-2026-09-22.md",
                        "quote": "아쿠아락E는 전용 조인트 마감 후 시공표준에 따른 도막방수·타일 시공을 조건으로 설명한다.",
                    }
                ],
                "scope_limit": "테스트 적용 한계 명시 기준 별도 확인 필요",
                "action_checklist": ["제품코드 별도 확인하기", "도막방수 시스템 확인하기"],
                "valid_from": "2026-02-01",
            }
            r1 = score_secondary_knowledge(exag_cand, graph=g)
            self.assertFalse(r1["approved"])
            self.assertTrue(any("exaggeration" in reason for reason in r1["hold_reasons"]))

            forged_cand = dict(exag_cand)
            forged_cand["title"] = "정상 제목"
            forged_cand["verified_insight"] = "정상 인사이트 설명입니다."
            forged_cand["evidence"] = [
                {"source_doc": "wiki/gypsum/external-2026-09-22.md", "quote": "원문에 존재하지 않는 조작 인용문"}
            ]
            r2 = score_secondary_knowledge(forged_cand, graph=g)
            self.assertFalse(r2["approved"])
            self.assertTrue(any("ungrounded quote" in reason for reason in r2["hold_reasons"]))

            private_hits = {"w999": {"span": "비공개현장고객홍길동단가비밀메모"}}
            leak_cand = dict(exag_cand)
            leak_cand["title"] = "아쿠아락E 조인트 마감 조건"
            leak_cand["verified_insight"] = "아쿠아락E 도막방수 조건에 현장고객홍길동단가비밀 이 섞여 들어간 경우"
            r3 = score_secondary_knowledge(leak_cand, graph=g, private_hits=private_hits)
            self.assertFalse(r3["approved"])
            self.assertTrue(any("private text leak" in reason for reason in r3["hold_reasons"]))
        finally:
            g.close()

    def test_full_p2_to_p5_clean_clone_fixtures_and_hitl_gate(self) -> None:
        sandbox_parent = ENGINE_DIR.parent / "daesan-nextgen-harness" / "sandboxes"
        sandbox_parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=str(sandbox_parent), prefix="p2p5-") as td:
            g_db = Path(td) / "graph.sqlite"
            m_db = Path(td) / "memory.sqlite"
            # Default run MUST NOT auto-promote to LTM (pauses at awaiting_human)
            summary_hitl = run_p2_p5_pipeline(
                g_db, m_db, as_of="2026-12-18", use_bundled_fixtures=True
            )
            self.assertEqual(summary_hitl["ingest"]["loaded_docs"], 5)
            self.assertEqual(summary_hitl["ingest"]["source_mode"], "bundled_public_fixtures")
            self.assertEqual(summary_hitl["awaiting_human_count"], 4)
            self.assertEqual(summary_hitl["promoted_count"], 0)
            self.assertEqual(summary_hitl["active_ltm_count"], 0)
            self.assertEqual(summary_hitl["rejected_count"], 0)
            self.assertGreaterEqual(summary_hitl["avg_semantic_support_ratio"], 0.45)
            self.assertNotIn("legacy_baseline_avg_score", summary_hitl)
            self.assertNotIn("delta_vs_legacy", summary_hitl)

            # Explicit human approval promotes ONLY approved IDs
            g_db2 = Path(td) / "graph2.sqlite"
            m_db2 = Path(td) / "memory2.sqlite"
            summary_approved = run_p2_p5_pipeline(
                g_db2,
                m_db2,
                as_of="2026-12-18",
                use_bundled_fixtures=True,
                human_approved_ids={"stm-gypsum-01", "stm-mdf-01"},
            )
            self.assertEqual(summary_approved["promoted_count"], 2)
            self.assertEqual(summary_approved["awaiting_human_count"], 2)
            self.assertEqual(summary_approved["active_ltm_count"], 2)


class TestAutonomousOrchestratorAndMinerHardening(unittest.TestCase):
    def test_no_forced_principle_fallback_on_neutral_text(self) -> None:
        self.assertEqual(
            _match_principles("합판의 표면 색상은 밝은 갈색이다. 합판의 뒷면 색상은 어두운 갈색이다."),
            [],
        )

    def test_enforces_cross_family_and_hitl_and_budget(self) -> None:
        from contracts import AgentBudget
        from llm_orchestrator import (
            AutonomousDiscoveryGraph,
            OfflineCriticProvider,
            OfflineDetectiveProvider,
        )

        g = TypedGraphRAGEngine(":memory:")
        try:
            build_real_corpus_graph(g, use_bundled_fixtures=True)
            det = OfflineDetectiveProvider()
            crit = OfflineCriticProvider(graph=g)

            with self.assertRaises(ValueError):
                AutonomousDiscoveryGraph(graph=g, detective=det, critic=det)

            orch = AutonomousDiscoveryGraph(graph=g, detective=det, critic=crit)
            good_cand = {
                "material_family": "석고보드",
                "title": "아쿠아락E 방수석고보드 조인트·도막방수 경계 검증",
                "myth_busted": "방수석고보드만 쓰면 욕조·샤워 구역 도막방수 없이 방수가 끝난다는 현장 통념",
                "verified_insight": "아쿠아락E는 전용 조인트 마감 후 시공표준에 따른 도막방수·타일 시공을 조건으로 하며 욕조·샤워 등 직접 물에 노출되는 습윤부 타일 바탕재로 부적합하다.",
                "cross_material_principle": "단일 명칭·색상·수치만으로 자재 성능 확정 금지",
                "evidence": [
                    {
                        "source_doc": "wiki/gypsum/external-2026-09-22.md",
                        "quote": "아쿠아락E는 전용 조인트 마감 후 시공표준에 따른 도막방수·타일 시공을 조건으로 설명한다.",
                    },
                    {
                        "source_doc": "wiki/gypsum/external-2026-09-22.md",
                        "quote": "욕조·샤워 등 직접 물에 노출되는 습윤부 타일 바탕재로 부적합하다고 명시한다.",
                    },
                ],
                "scope_limit": "Knauf·USG 공식 자료 기준이며 국내 개별 SKU 인정서 별도 확인 필요",
                "action_checklist": ["발주서에 제품코드와 도막방수 시스템 기재", "직접 물노출 습윤부 적용 제외 확인"],
                "valid_from": "2026-02-01",
            }
            res = orch.run_candidate("run-hitl-1", good_cand)
            self.assertEqual(res.state.status, "awaiting_human")
            res_reject = orch.resume_human_decision(res, approved=False, reviewer_note="현장 사진 보강 필요")
            self.assertEqual(res_reject.state.status, "held")

            tight_orch = AutonomousDiscoveryGraph(
                graph=g, detective=det, critic=crit, budget=AgentBudget(max_tokens=200)
            )
            res_budget = tight_orch.run_candidate("run-budget-1", good_cand)
            self.assertEqual(res_budget.state.status, "budget_exceeded")
        finally:
            g.close()

    def test_p0_blocks_negation_unit_digits_direction_and_unrelated_claims(self) -> None:
        """Reproduces all 7 adversarial cases from external agency recheck-c7e4699.py."""
        from unittest.mock import patch
        import auto_miner as a

        cases = [
            ("control", "합판의 표면 색상은 밝은 갈색이다", "합판의 표면 색상은 밝은 갈색이다", True),
            ("original", "합판의 표면 색상은 밝은 갈색이다", "해당 합판을 설치하면 전기료가 83% 줄어든다", False),
            ("negation", "이 합판은 방수 성능을 보장하지 않는다", "이 합판은 방수 성능을 보장한다", False),
            ("unit", "합판의 최대 허용 두께는 9.5mm이다", "합판의 최대 허용 두께는 9.5cm이다", False),
            ("digits", "합판의 최대 허용 두께는 183mm이다", "합판의 최대 허용 두께는 83mm이다", False),
            ("direction", "합판의 권장 두께는 12mm 이상이다", "합판의 권장 두께는 12mm 이하이다", False),
            ("unrelated", "합판의 표면 색상은 밝은 갈색이다", "합판의 운송은 부산 항구에서 시작된다", False),
        ]
        for name, quote, claim, should_pass in cases:
            raw = (
                f"title: 합판 외관 시험\nsource_id: PROBE\n"
                f"## 원문에서 확인한 내용\n{quote}. 합판의 뒷면 색상은 어두운 갈색이다.\n"
                f"## 활용 제안\n{claim}.\n"
                f"## 적용 한계\n이 시험은 국내 개별 SKU의 성능을 대체하지 않는다.\n"
            )
            with patch.object(
                a,
                "_resolve_corpus_entries",
                return_value=("synthetic", [dict(rel_path="wiki/test/probe.md", family="합판", title="합판 외관 시험", body=raw)]),
            ):
                res = a.run_autonomous_9family_engine()
                self.assertEqual(res["mined_items_total"], 1, msg=name)
                self.assertEqual(res["promoted_ltm_count"], 0, msg=name)
                if should_pass:
                    self.assertEqual(res["awaiting_human_count"], 1, msg=name)
                    self.assertEqual(res["held_count"], 0, msg=name)
                else:
                    self.assertEqual(res["awaiting_human_count"], 0, msg=name)
                    self.assertEqual(res["held_count"], 1, msg=name)

    def test_p0_strict_bool_human_reviewer_decisions(self) -> None:
        from llm_orchestrator import (
            AutonomousDiscoveryGraph,
            OfflineCriticProvider,
            OfflineDetectiveProvider,
        )

        for bad_val in ("false", "true", "0", 1, 0, None, []):
            with self.assertRaises(TypeError):
                run_autonomous_9family_engine(
                    use_bundled_fixtures=True,
                    human_reviewer_decisions={"G-E03": bad_val},  # type: ignore[dict-item]
                )

        g = TypedGraphRAGEngine(":memory:")
        try:
            build_real_corpus_graph(g, use_bundled_fixtures=True)
            orch = AutonomousDiscoveryGraph(
                graph=g, detective=OfflineDetectiveProvider(), critic=OfflineCriticProvider(graph=g)
            )
            cand = {
                "material_family": "석고보드",
                "title": "아쿠아락E 방수석고보드 조인트·도막방수 경계 검증",
                "myth_busted": "방수석고보드만 쓰면 욕조·샤워 구역 도막방수 없이 방수가 끝난다는 현장 통념",
                "verified_insight": "아쿠아락E는 전용 조인트 마감 후 시공표준에 따른 도막방수·타일 시공을 조건으로 하며 욕조·샤워 등 직접 물에 노출되는 습윤부 타일 바탕재로 부적합하다.",
                "cross_material_principle": "단일 명칭·색상·수치만으로 자재 성능 확정 금지",
                "evidence": [
                    {"source_doc": "wiki/gypsum/external-2026-09-22.md", "quote": "아쿠아락E는 전용 조인트 마감 후 시공표준에 따른 도막방수·타일 시공을 조건으로 설명한다."},
                    {"source_doc": "wiki/gypsum/external-2026-09-22.md", "quote": "욕조·샤워 등 직접 물에 노출되는 습윤부 타일 바탕재로 부적합하다고 명시한다."},
                ],
                "scope_limit": "Knauf·USG 공식 자료 기준이며 국내 개별 SKU 인정서 별도 확인 필요",
                "action_checklist": ["발주서에 제품코드와 도막방수 시스템 기재", "직접 물노출 습윤부 적용 제외 확인"],
                "valid_from": "2026-02-01",
            }
            res = orch.run_candidate("run-bool-check", cand)
            with self.assertRaises(TypeError):
                orch.resume_human_decision(res, approved="false")  # type: ignore[arg-type]
        finally:
            g.close()

    def test_p0_post_approval_content_mutation_invalidates_approval(self) -> None:
        from llm_orchestrator import (
            AutonomousDiscoveryGraph,
            OfflineCriticProvider,
            OfflineDetectiveProvider,
        )

        g = TypedGraphRAGEngine(":memory:")
        m = MemoryLedger(":memory:")
        try:
            build_real_corpus_graph(g, use_bundled_fixtures=True)
            orch = AutonomousDiscoveryGraph(
                graph=g, detective=OfflineDetectiveProvider(), critic=OfflineCriticProvider(graph=g)
            )
            cand = {
                "material_family": "석고보드",
                "title": "아쿠아락E 방수석고보드 조인트·도막방수 경계 검증",
                "myth_busted": "방수석고보드만 쓰면 욕조·샤워 구역 도막방수 없이 방수가 끝난다는 현장 통념",
                "verified_insight": "아쿠아락E는 전용 조인트 마감 후 시공표준에 따른 도막방수·타일 시공을 조건으로 하며 욕조·샤워 등 직접 물에 노출되는 습윤부 타일 바탕재로 부적합하다.",
                "cross_material_principle": "단일 명칭·색상·수치만으로 자재 성능 확정 금지",
                "evidence": [
                    {"source_doc": "wiki/gypsum/external-2026-09-22.md", "quote": "아쿠아락E는 전용 조인트 마감 후 시공표준에 따른 도막방수·타일 시공을 조건으로 설명한다."},
                    {"source_doc": "wiki/gypsum/external-2026-09-22.md", "quote": "욕조·샤워 등 직접 물에 노출되는 습윤부 타일 바탕재로 부적합하다고 명시한다."},
                ],
                "scope_limit": "Knauf·USG 공식 자료 기준이며 국내 개별 SKU 인정서 별도 확인 필요",
                "action_checklist": ["발주서에 제품코드와 도막방수 시스템 기재", "직접 물노출 습윤부 적용 제외 확인"],
                "valid_from": "2026-02-01",
            }
            res = orch.run_candidate("run-mut-1", cand)
            self.assertEqual(res.state.status, "awaiting_human")
            res = orch.resume_human_decision(res, approved=True, reviewer_note="검토 승인")
            self.assertEqual(res.state.status, "approved")
            saved_hash = res.approved_content_hash
            self.assertTrue(bool(saved_hash))

            # Tamper with content AFTER human approval
            res.state.hypothesis["verified_insight"] = "아쿠아락E는 모든 습윤부에서 도막방수 없이도 100% 방수된다."
            self.assertFalse(orch.assert_approval_valid(res))
            self.assertEqual(res.state.status, "held")
            self.assertTrue(res.state.human_decision["invalidated"])

            # Even if someone bypasses orchestrator and calls MemoryLedger directly with old approved hash:
            m.ingest_to_stm("stm-mut", "s1", "석고보드", cand["title"], res.state.hypothesis["verified_insight"], cand["evidence"], cand["scope_limit"], "2026-12-19")
            promo = m.promote_to_ltm(
                stm_id="stm-mut",
                ltm_id="ltm-mut",
                material_family="석고보드",
                title=cand["title"],
                myth_busted=cand["myth_busted"],
                verified_insight=res.state.hypothesis["verified_insight"],
                cross_material_principle=cand["cross_material_principle"],
                evidence_items=cand["evidence"],
                scope_limit=cand["scope_limit"],
                action_checklist=cand["action_checklist"],
                score_total=95.0,
                score_breakdown=res.eval_breakdown,
                promoted_at="2026-12-19",
                valid_from="2026-02-01",
                approved_content_hash=saved_hash,
            )
            self.assertFalse(promo["promoted"])
            self.assertEqual(promo["reason"], "approval_invalidated")
            self.assertEqual(m.list_active_ltm(as_of="2026-12-19"), [])
        finally:
            g.close()
            m.close()

    def test_p0_blocks_quote_prepended_unrelated_smuggling(self) -> None:
        g = TypedGraphRAGEngine(":memory:")
        try:
            g.upsert_doc(
                "wiki/plywood/fake-color.md",
                "합판",
                "합판 색상 메모",
                "합판의 표면 색상은 밝은 갈색이다. 합판의 뒷면 색상은 어두운 갈색이다.",
                valid_from="2026-09-22",
            )
            smuggled = {
                "material_family": "합판",
                "title": "합판 외관 시험",
                "myth_busted": "합판 외관 및 운송 통념 반증",
                "verified_insight": "합판의 표면 색상은 밝은 갈색이다. 이를 바탕으로 합판의 운송은 부산 항구에서 시작된다.",
                "cross_material_principle": "",
                "evidence": [
                    {"source_doc": "wiki/plywood/fake-color.md", "quote": "합판의 표면 색상은 밝은 갈색이다."},
                ],
                "scope_limit": "테스트 기준이며 국내 개별 SKU 성능을 대체하지 않는다.",
                "action_checklist": ["합판 표면 색상 확인하기", "국내 개별 SKU 시험성적서 대조하기"],
                "valid_from": "2026-09-22",
            }
            res = score_secondary_knowledge(smuggled, graph=g)
            self.assertFalse(res["approved"])
            self.assertLessEqual(res["total_score"], 35.0)
        finally:
            g.close()

    def test_autonomous_miner_pauses_at_hitl_and_works_on_clean_clone(self) -> None:
        # 1. Clean-clone bundled fixtures mode MUST pass without local docs/knowledge-expansion
        clean_summary = run_autonomous_9family_engine(
            ":memory:", ":memory:", as_of="2026-12-18", use_bundled_fixtures=True
        )
        self.assertEqual(clean_summary["corpus_source"], "bundled_public_fixtures")
        self.assertEqual(clean_summary["promoted_ltm_count"], 0)  # HITL enforced!
        self.assertGreaterEqual(clean_summary["awaiting_human_count"], 4)
        self.assertNotIn("legacy_baseline_avg_score", clean_summary)
        self.assertNotIn("delta_vs_legacy", clean_summary)

        # 2. Local corpus (or bundled fallback on clean Git clone) MUST enforce HITL & honest metrics
        full_summary = run_autonomous_9family_engine(":memory:", ":memory:", as_of="2026-12-18")
        self.assertEqual(full_summary["promoted_ltm_count"], 0)
        self.assertGreaterEqual(full_summary["awaiting_human_count"], 4)
        self.assertGreater(full_summary["avg_semantic_support_ratio"], 0.20)


    def test_p0_blocks_stale_id_only_approval_after_source_change(self) -> None:
        """If source content changes after initial pending review or LTM approval, a stale ID-only bool approval MUST NOT promote the mutated content."""
        from unittest.mock import patch
        import sqlite3
        import auto_miner as am

        def _make_doc(line: str) -> str:
            return (
                "title: 합판 외관 시험\n"
                "source_id: PROBE\n"
                "## 원문에서 확인한 내용\n"
                f"{line}. 합판의 뒷면 색상은 어두운 갈색이다.\n"
                "## 활용 제안\n"
                f"{line}.\n"
                "## 적용 한계\n"
                "이 시험은 국내 개별 SKU의 성능을 대체하지 않는다.\n"
            )

        before = "합판의 표면 색상은 밝은 갈색이다"
        after = "합판의 표면 색상은 선명한 청색이다"

        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            mem_db = Path(d) / "mem.db"
            with patch.object(
                am,
                "_resolve_corpus_entries",
                return_value=("synthetic", [dict(rel_path="wiki/test/probe.md", family="합판", title="합판 외관 시험", body=_make_doc(before))]),
            ):
                r1 = am.run_autonomous_9family_engine(memory_db_path=mem_db, human_reviewer_decisions=None)
            self.assertEqual(r1["awaiting_human_count"], 1)
            self.assertEqual(r1["promoted_ltm_count"], 0)

            # Content mutates before approval, caller passes stale ID-only {"PROBE": True}
            with patch.object(
                am,
                "_resolve_corpus_entries",
                return_value=("synthetic", [dict(rel_path="wiki/test/probe.md", family="합판", title="합판 외관 시험", body=_make_doc(after))]),
            ):
                r2 = am.run_autonomous_9family_engine(memory_db_path=mem_db, human_reviewer_decisions={"PROBE": True})
            self.assertEqual(r2["promoted_ltm_count"], 0)
            self.assertEqual(r2["held_count"], 1)
            with sqlite3.connect(mem_db) as conn:
                rows = conn.execute("SELECT verified_insight FROM ltm_knowledge WHERE status='active'").fetchall()
            self.assertEqual(rows, [])

    def test_p0_ltm_versioning_supersedes_without_unique_crash(self) -> None:
        """Re-approving updated content with an explicit content_hash MUST supersede v1 and insert v2 cleanly without SQLite UNIQUE crash."""
        from unittest.mock import patch
        import sqlite3
        import auto_miner as am

        def _make_doc(line: str) -> str:
            return (
                "title: 합판 외관 시험\n"
                "source_id: PROBE\n"
                "## 원문에서 확인한 내용\n"
                f"{line}. 합판의 뒷면 색상은 어두운 갈색이다.\n"
                "## 활용 제안\n"
                f"{line}.\n"
                "## 적용 한계\n"
                "이 시험은 국내 개별 SKU의 성능을 대체하지 않는다.\n"
            )

        before = "합판의 표면 색상은 밝은 갈색이다"
        after = "합판의 표면 색상은 선명한 청색이다"

        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            mem_db = Path(d) / "mem.db"
            # Step 1: approve v1
            with patch.object(
                am,
                "_resolve_corpus_entries",
                return_value=("synthetic", [dict(rel_path="wiki/test/probe.md", family="합판", title="합판 외관 시험", body=_make_doc(before))]),
            ):
                r1 = am.run_autonomous_9family_engine(memory_db_path=mem_db, human_reviewer_decisions={"PROBE": True})
            self.assertEqual(r1["promoted_ltm_count"], 1)

            # Step 2: content changes; stale ID-only approval MUST NOT crash or overwrite v1
            with patch.object(
                am,
                "_resolve_corpus_entries",
                return_value=("synthetic", [dict(rel_path="wiki/test/probe.md", family="합판", title="합판 외관 시험", body=_make_doc(after))]),
            ):
                r2_stale = am.run_autonomous_9family_engine(memory_db_path=mem_db, human_reviewer_decisions={"PROBE": True})
                self.assertEqual(r2_stale["held_count"], 1)
                self.assertEqual(r2_stale["promoted_ltm_count"], 1)  # still only v1 active

                # Step 3: get exact hash for updated content and submit hash-bound re-approval
                r2_review = am.run_autonomous_9family_engine(memory_db_path=mem_db, human_reviewer_decisions=None)
                # Extract current hash from awaiting_human or compute directly
                with sqlite3.connect(mem_db) as conn:
                    new_hash = conn.execute("SELECT content_hash FROM stm_inbox WHERE stm_id='stm-probe'").fetchone()[0]
                r3 = am.run_autonomous_9family_engine(
                    memory_db_path=mem_db,
                    human_reviewer_decisions={"PROBE": {"approved": True, "content_hash": new_hash}},
                )
            self.assertEqual(r3["promoted_ltm_count"], 1)
            with sqlite3.connect(mem_db) as conn:
                rows = conn.execute(
                    "SELECT ltm_id, status, supersedes_ltm_id, verified_insight FROM ltm_knowledge ORDER BY rowid ASC"
                ).fetchall()
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0][1], "superseded")
            self.assertEqual(rows[1][0], "ltm-probe-v2")
            self.assertEqual(rows[1][1], "active")
            self.assertEqual(rows[1][2], "ltm-probe")
            self.assertIn("선명한 청색", rows[1][3])


if __name__ == "__main__":
    unittest.main(verbosity=2)
