"""End-to-End & Adversarial Test Suite for P2 + P3 + P4 + P5 Next-Gen Engine."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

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
            # Principle 1 spans ALL 4 material families (MDF, 단열재·투습방수지, 도어·철물, 석고보드)
            self.assertEqual(by_id["principle:single-label-illusion"]["cross_material_count"], 4)
            # Principle 2 spans 3 material families (MDF, 단열재·투습방수지, 석고보드)
            self.assertEqual(by_id["principle:component-vs-assembly"]["cross_material_count"], 3)
            # Multi-hop traversal from gypsum reaches principle and other materials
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

            # Duplicate promotion must be blocked
            m.ingest_to_stm("stm-dup", "s2", "석고보드", "방수 경계", "방수보드는 방수층이 아니다", [], "한계 명시", "2026-12-18")
            res_dup = m.promote_to_ltm(
                "stm-dup", "ltm-dup", "석고보드", "방수 경계", "통념", "방수보드는 방수층이 아니다",
                "공통원리", [{"source_doc": "a.md", "quote": "q"}], "한계 명시", ["체크1", "체크2"],
                95.0, {"myth_busting": 20.0}, "2026-12-18", valid_from="2026-01-01",
            )
            self.assertFalse(res_dup["promoted"])
            self.assertEqual(res_dup["reason"], "duplicate")

            # Supersession replaces ltm-1 with ltm-2
            m.ingest_to_stm("stm-2", "s3", "석고보드", "방수 경계 v2", "개정된 도막방수 기준", [], "한계 명시", "2026-12-18")
            res2 = m.promote_to_ltm(
                "stm-2", "ltm-2", "석고보드", "방수 경계 v2", "통념", "개정된 도막방수 기준",
                "공통원리", [{"source_doc": "a.md", "quote": "q"}], "한계 명시", ["체크1", "체크2"],
                98.0, {"myth_busting": 20.0}, "2026-12-18", valid_from="2026-06-01", supersedes_ltm_id="ltm-1",
            )
            self.assertTrue(res2["promoted"])
            active_ids = [r["ltm_id"] for r in m.list_active_ltm(as_of="2026-12-18")]
            self.assertEqual(active_ids, ["ltm-2"])

            # Demotion on refutation hides card from active LTM
            m.demote_ltm("ltm-2", "반증 사례 발견으로 보류")
            self.assertEqual(m.list_active_ltm(as_of="2026-12-18"), [])
            self.assertEqual(m.stats().get("ltm_demoted"), 1)
        finally:
            m.close()


class TestP2P5EndToEndAndAdversarial(unittest.TestCase):
    def test_adversarial_poison_blocked(self) -> None:
        g = TypedGraphRAGEngine(":memory:")
        try:
            build_real_corpus_graph(g)
            # 1. Exaggeration ("100% 방수 보장") must fail
            exag_cand = {
                "title": "방수석고보드 100% 방수 보장 비법",
                "myth_busted": "방수석고보드 통념 반증",
                "verified_insight": "이 시공이면 100% 방수 보장이 됩니다.",
                "cross_material_principle": "단일 명칭 착시 금지 공통 원리",
                "evidence": [
                    {
                        "source_doc": "wiki/gypsum/external-2026-09-22.md",
                        "quote": "아쿠아락E는 전용 조인트 마감 후 시공표준에 따른 도막방수·타일 시공을 조건으로 설명한다.",
                    }
                ],
                "scope_limit": "테스트 적용 한계 명시 15자 이상",
                "action_checklist": ["체크1", "체크2"],
                "valid_from": "2026-02-01",
            }
            r1 = score_secondary_knowledge(exag_cand, graph=g)
            self.assertFalse(r1["approved"])
            self.assertTrue(any("exaggeration" in reason for reason in r1["hold_reasons"]))

            # 2. Forged quote not in real file must fail
            forged_cand = dict(exag_cand)
            forged_cand["title"] = "정상 제목"
            forged_cand["verified_insight"] = "정상 인사이트 설명입니다."
            forged_cand["evidence"] = [
                {"source_doc": "wiki/gypsum/external-2026-09-22.md", "quote": "원문에 존재하지 않는 조작 인용문"}
            ]
            r2 = score_secondary_knowledge(forged_cand, graph=g)
            self.assertFalse(r2["approved"])
            self.assertTrue(any("ungrounded quote" in reason for reason in r2["hold_reasons"]))

            # 3. Private w* mid-span leak (10+ chars) must fail
            private_hits = {"w999": {"span": "비공개현장고객홍길동단가비밀메모"}}
            leak_cand = dict(exag_cand)
            leak_cand["title"] = "정상 제목"
            leak_cand["verified_insight"] = "본문 중간에 현장고객홍길동단가비밀 이 섞여 들어간 경우"
            r3 = score_secondary_knowledge(leak_cand, graph=g, private_hits=private_hits)
            self.assertFalse(r3["approved"])
            self.assertTrue(any("private text leak" in reason for reason in r3["hold_reasons"]))
        finally:
            g.close()

    def test_full_p2_to_p5_real_public_corpus_persistent_sqlite(self) -> None:
        # Must run strictly inside approved isolated harness sandbox path
        sandbox_parent = ENGINE_DIR.parent / "daesan-nextgen-harness" / "sandboxes"
        sandbox_parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=str(sandbox_parent), prefix="p2p5-") as td:
            g_db = Path(td) / "graph.sqlite"
            m_db = Path(td) / "memory.sqlite"
            summary = run_p2_p5_pipeline(g_db, m_db, as_of="2026-12-18")
            self.assertEqual(summary["ingest"]["loaded_docs"], 5)
            self.assertEqual(summary["promoted_count"], 4)
            self.assertEqual(summary["rejected_count"], 0)
            self.assertEqual(summary["active_ltm_count"], 4)
            self.assertEqual(len(summary["cross_material_principles"]), 2)
            self.assertGreaterEqual(summary["multi_material_avg_score"], 95.0)
            self.assertGreaterEqual(summary["delta_vs_legacy"], 55.0)


class TestAutonomousOrchestratorAnd9FamilyMiner(unittest.TestCase):
    def test_enforces_cross_family_and_hitl_and_budget(self) -> None:
        from contracts import AgentBudget
        from llm_orchestrator import (
            AutonomousDiscoveryGraph,
            OfflineCriticProvider,
            OfflineDetectiveProvider,
        )

        g = TypedGraphRAGEngine(":memory:")
        try:
            build_real_corpus_graph(g)
            det = OfflineDetectiveProvider()
            crit = OfflineCriticProvider(graph=g)

            # Same family must be rejected
            with self.assertRaises(ValueError):
                AutonomousDiscoveryGraph(graph=g, detective=det, critic=det)

            orch = AutonomousDiscoveryGraph(graph=g, detective=det, critic=crit)
            good_cand = {
                "material_family": "석고보드",
                "title": "방수석고보드 경계 검증",
                "myth_busted": "방수석고보드만 쓰면 욕실 방수가 끝난다는 현장 통념",
                "verified_insight": "아쿠아락E는 전용 조인트 마감과 도막방수 조건이 필요하다.",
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
                "scope_limit": "Knauf·USG 공식 자료 기준이며 국내 개별 SKU 인정서 확인 필요",
                "action_checklist": ["제품코드 확인", "도막방수 시스템 확인"],
                "valid_from": "2026-02-01",
            }
            res = orch.run_candidate("run-hitl-1", good_cand)
            self.assertEqual(res.state.status, "awaiting_human")
            res_reject = orch.resume_human_decision(res, approved=False, reviewer_note="현장 사진 보강 필요")
            self.assertEqual(res_reject.state.status, "held")

            # Budget exceeded must halt safely
            tight_orch = AutonomousDiscoveryGraph(
                graph=g, detective=det, critic=crit, budget=AgentBudget(max_tokens=200)
            )
            res_budget = tight_orch.run_candidate("run-budget-1", good_cand)
            self.assertEqual(res_budget.state.status, "budget_exceeded")
        finally:
            g.close()

    def test_zero_hardcoding_9_material_families_autonomous_run(self) -> None:
        from auto_miner import run_autonomous_9family_engine

        summary = run_autonomous_9family_engine(":memory:", ":memory:", as_of="2026-12-18")
        self.assertEqual(summary["corpus_files"], 11)
        self.assertEqual(summary["material_families_count"], 9)
        self.assertGreaterEqual(summary["mined_items_total"], 45)
        self.assertEqual(summary["promoted_ltm_count"], summary["mined_items_total"])
        self.assertEqual(summary["held_count"], 0)
        self.assertGreaterEqual(summary["overall_avg_score"], 95.0)
        self.assertEqual(len(summary["cross_material_principles"]), 3)
        self.assertGreaterEqual(summary["graph_stats"]["typed_edges"], 70)


if __name__ == "__main__":
    unittest.main(verbosity=2)
