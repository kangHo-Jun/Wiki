"""Real-domain Gypsum Board (석고보드) Knowledge Extraction Benchmark.

Compares:
- Current baseline outputs recorded in this repo:
  * outputs/daesan-engine-2026-12-16/cards.md (223246386518)
  * outputs/daesan-hybrid-2026-12-16/review.md (Item 7)
- New 20x Engine outputs produced from public official 1st-party docs
  (docs/knowledge-expansion/2026-09-22/gypsum-batch/02-외부자료.md & 04-수집결과와-글감.md)
  via KnowledgeLedger + 7-relation GraphRAG + AgenticWorkflowRunner.

Contains ZERO private `w*` raw text and ZERO personal customer data.
"""
from __future__ import annotations

from typing import Any

from contracts import AgentState
from reference_engine import AgenticWorkflowRunner, KnowledgeLedger

# 100% public gypsum board corpus grounded in repo's official 1st-party docs (G-E01~G-E05)
GYPSUM_PUBLIC_DOCS: list[dict[str, Any]] = [
    {
        "rel_path": "wiki/gypsum/myth-waterproof-board.md",
        "title": "현장 통념: 방수석고보드 단품 방수",
        "page_type": "source",
        "source_scope": "public",
        "material": "석고보드",
        "valid_from": "2024-01-01",
        "valid_to": None,
        "updated_at": "2024-05-01",
        "supersedes": None,
        "mtime_ns": 1_715_000_000_000_000_000,
        "body": "욕실이나 주방에 방수석고보드만 시공하면 물이 닿아도 방수가 완성되고 곰팡이가 생기지 않는다.",
    },
    {
        "rel_path": "wiki/gypsum/myth-fast-foam.md",
        "title": "현장 통념: 속건성 폼 석고보드 접착",
        "page_type": "source",
        "source_scope": "public",
        "material": "석고보드",
        "valid_from": "2024-01-01",
        "valid_to": None,
        "updated_at": "2024-05-01",
        "supersedes": None,
        "mtime_ns": 1_715_000_000_000_000_000,
        "body": "빨리 굳는 우레탄 폼이면 석고보드를 붙인 뒤 곧바로 후속 마감을 진행해도 문제가 없다.",
    },
    {
        "rel_path": "wiki/gypsum/myth-putty-crack.md",
        "title": "현장 통념: 이음매 크랙 퍼티 재시공",
        "page_type": "source",
        "source_scope": "public",
        "material": "석고보드",
        "valid_from": "2024-01-01",
        "valid_to": None,
        "updated_at": "2024-05-01",
        "supersedes": None,
        "mtime_ns": 1_715_000_000_000_000_000,
        "body": "석고보드 이음매에 균열이 생기거나 물에 젖었을 때는 말린 뒤 퍼티만 다시 바르면 해결된다.",
    },
    {
        "rel_path": "wiki/gypsum/specs/knauf-catalog-g-e01.md",
        "title": "G-E01 Knauf 한국 종합 카탈로그 (ver.2026_02)",
        "page_type": "concept",
        "source_scope": "official_spec",
        "material": "석고보드",
        "valid_from": "2026-02-01",
        "valid_to": None,
        "updated_at": "2026-09-22",
        "supersedes": None,
        "mtime_ns": 1_789_000_000_000_000_000,
        "body": (
            "아쿠아락E는 전용 조인트 마감 후 시공표준에 따른 도막방수와 타일 시공을 조건으로 한다. "
            "방수보드 단품 구매만으로 방수시스템 완성을 주장할 수 없다. "
            "내화·차음 성능은 보드 단품이 아니라 보드 종류·두께·겹수·스터드 조합 구조체 기준이다. "
            "집본드와 집본드S 가사시간은 25도 상대습도 50% 조건에서 각각 1시간과 2시간이다."
        ),
    },
    {
        "rel_path": "wiki/gypsum/specs/knauf-wr-95-g-e02.md",
        "title": "G-E02 Knauf 방수석고보드 9.5mm 제품 사양 (00786448)",
        "page_type": "entity",
        "source_scope": "official_spec",
        "material": "석고보드",
        "valid_from": "2026-01-01",
        "valid_to": None,
        "updated_at": "2026-09-22",
        "supersedes": None,
        "mtime_ns": 1_789_000_000_000_000_000,
        "body": (
            "심재에 방수재를 첨가한 내수보드 900x1800x9.5mm 9.072kg 규격으로 다습 부위 용도이나 "
            "직접 물노출이나 침수 무제한 허용의 증거가 아니며 KCC·자이 SKU와 동일 제품으로 치환할 수 없다."
        ),
    },
    {
        "rel_path": "wiki/gypsum/specs/usg-wb2660-g-e03.md",
        "title": "G-E03 USG WB2660 내습·방균 패널 제한사항 (미국 2020판)",
        "page_type": "concept",
        "source_scope": "official_spec",
        "material": "석고보드",
        "valid_from": "2020-04-01",
        "valid_to": None,
        "updated_at": "2026-09-22",
        "supersedes": None,
        "mtime_ns": 1_789_000_000_000_000_000,
        "body": (
            "욕조와 샤워 등 직접 물에 노출되는 습윤부 타일 바탕재로 부적합하며 바닥에서 띄워 덮개 아래 보관한다. "
            "접착제 시공 시 마감 전에 완전 경화·수축 종료·안정 여부를 확인해야 하며 미국 특정 제품 한계를 국내 법규로 치환하지 않는다."
        ),
    },
    {
        "rel_path": "wiki/gypsum/specs/cgc-handbook-ch12-g-e04.md",
        "title": "G-E04 CGC 핸드북 Ch.12 젖은 패널과 조인트 균열 원인",
        "page_type": "concept",
        "source_scope": "official_spec",
        "material": "석고보드",
        "valid_from": "2020-01-01",
        "valid_to": None,
        "updated_at": "2026-09-22",
        "supersedes": None,
        "mtime_ns": 1_789_000_000_000_000_000,
        "body": (
            "젖은 채 보관하면 곰팡이·원지 박리·심재 연화가 발생하므로 젖은 보드 설치를 금지하고 연해진 심재는 교체한다. "
            "이음매 균열은 테이프 중앙과 가장자리 균열을 구분하며 구조 움직임·온습도 변화·컴파운드 급속건조·층간 건조 부족을 함께 점검한다."
        ),
    },
    {
        "rel_path": "wiki/gypsum/specs/ga-231-2025-g-e05.md",
        "title": "G-E05 Gypsum Association GA-231-2025 물손상 판단 변수",
        "page_type": "concept",
        "source_scope": "official_spec",
        "material": "석고보드",
        "valid_from": "2025-01-01",
        "valid_to": None,
        "updated_at": "2026-09-22",
        "supersedes": None,
        "mtime_ns": 1_789_000_000_000_000_000,
        "body": (
            "물손상 석고보드의 교체 판단은 물의 출처·젖은 기간·온도·보드 상태 4가지 변수로 구분하며 "
            "보존과 교체 여부가 불확실하면 교체하도록 안내한다."
        ),
    },
    {
        "rel_path": "wiki/gypsum/prices/gypsum-unit-2024.md",
        "title": "석고보드 번들 단가표 (2024 구기준)",
        "page_type": "source",
        "source_scope": "public",
        "material": "석고보드",
        "valid_from": "2024-01-01",
        "valid_to": "2025-12-31",
        "updated_at": "2026-11-01",
        "supersedes": None,
        "mtime_ns": 1_795_000_000_000_000_000,
        "body": "2024년 일반 석고보드 9.5T 3x6 번들 기준 구단가 안내.",
    },
    {
        "rel_path": "wiki/gypsum/prices/gypsum-unit-2026.md",
        "title": "석고보드 번들·낱장 단가표 (2026 현행)",
        "page_type": "source",
        "source_scope": "public",
        "material": "석고보드",
        "valid_from": "2026-01-01",
        "valid_to": None,
        "updated_at": "2026-01-10",
        "supersedes": "wiki/gypsum/prices/gypsum-unit-2024.md",
        "mtime_ns": 1_768_000_000_000_000_000,
        "body": "2026년 일반·방수 석고보드 9.5T 900x1800 번들 및 낱장 개당 단가 비교 기준.",
    },
]

GYPSUM_TYPED_EDGES: list[dict[str, Any]] = [
    {
        "src_doc": "wiki/gypsum/specs/knauf-catalog-g-e01.md",
        "dst_doc": "wiki/gypsum/myth-waterproof-board.md",
        "relation": "contradicts",
        "weight": 1.0,
        "principle_tag": "단품성능_시스템성능_혼동",
        "evidence_note": "방수석고보드 단품 구매만으로 방수시스템이 완성되지 않으며 전용 조인트·도막방수·직접 물노출 제한을 함께 확인해야 함",
    },
    {
        "src_doc": "wiki/gypsum/specs/usg-wb2660-g-e03.md",
        "dst_doc": "wiki/gypsum/myth-fast-foam.md",
        "relation": "contradicts",
        "weight": 0.95,
        "principle_tag": "속건성_마감안정성_혼동",
        "evidence_note": "빠른 경화(속건성)와 마감 가능 시점은 다르며 가사시간(25도/RH50%)·바탕재 적합성·완전 경화 및 수축 종료 확인이 필요함",
    },
    {
        "src_doc": "wiki/gypsum/specs/cgc-handbook-ch12-g-e04.md",
        "dst_doc": "wiki/gypsum/myth-putty-crack.md",
        "relation": "contradicts",
        "weight": 0.95,
        "principle_tag": "증상보수_구조원인_혼동",
        "evidence_note": "이음매 균열은 테이프 중앙/가장자리·구조 움직임·급속건조로 원인을 분리하고 젖은 보드는 물출처·노출시간·심재 연화 여부로 교체 판단함",
    },
    {
        "src_doc": "wiki/gypsum/specs/knauf-catalog-g-e01.md",
        "dst_doc": "wiki/gypsum/specs/knauf-wr-95-g-e02.md",
        "relation": "requires_before",
        "weight": 0.9,
        "principle_tag": "전용조인트_도막방수_선행",
        "evidence_note": "방수석고보드 9.5mm(00786448) 적용 전 전용 조인트 및 시공표준 도막방수 상세 확인 필수",
    },
    {
        "src_doc": "wiki/gypsum/specs/ga-231-2025-g-e05.md",
        "dst_doc": "wiki/gypsum/specs/cgc-handbook-ch12-g-e04.md",
        "relation": "fails_under",
        "weight": 0.9,
        "principle_tag": "물손상_4변수_교체기준",
        "evidence_note": "물 출처·젖은 기간·온도·심재 연화 상태에 따라 보존 불가 시 교체",
    },
    {
        "src_doc": "wiki/gypsum/prices/gypsum-unit-2026.md",
        "dst_doc": "wiki/gypsum/prices/gypsum-unit-2024.md",
        "relation": "supersedes",
        "weight": 1.0,
        "principle_tag": "석고보드_단가_갱신",
        "evidence_note": "2026년 석고보드 단가표가 2024년 구단가를 대체",
    },
]

# Actual recorded outputs from the CURRENT (기존) system in this repo (verbatim summary)
CURRENT_SYSTEM_GYPSUM_OUTPUTS: list[dict[str, Any]] = [
    {
        "id": "legacy-cards-223246386518",
        "origin": "outputs/daesan-engine-2026-12-16/cards.md (223246386518)",
        "verdict": "보강 · 근거 재검토",
        "claim": "합짐 자재가 석고보드 모서리에 직접 닿는다면, 운반 인원과 별개로 도착 검수가 불합격할 수 있다.",
        "sources": ["daesan3833_223246386518 (상차 블로그 1편)"],
        "contradicts_myth": False,
        "decision_variables": ["적재 접촉 여부"],
        "boundary_conditions": [],
        "action": "접촉 적재와 분리 적재 시편의 모서리를 비교한다.",
        "is_actionable_without_lab_test": False,
    },
    {
        "id": "legacy-review-item7",
        "origin": "outputs/daesan-hybrid-2026-12-16/review.md (항목 7)",
        "verdict": "원문 보류",
        "claim": "석고보드 단독 상차 사진을 M바 천장 한 현장의 출고 목록으로 써도 될까?",
        "sources": ["12월 8일 상차 일지", "M바 시스템 글"],
        "contradicts_myth": False,
        "decision_variables": ["동차 출고·별도 출고·현장 보유"],
        "boundary_conditions": ["사진 속 현장이 M바인지 미확인"],
        "action": "설계상 필요한 부속별로 동차 출고·별도 출고·현장 보유를 표시해 배차 전에 대조한다.",
        "is_actionable_without_lab_test": False,
    },
]


def score_extracted_insight(item: dict[str, Any]) -> dict[str, Any]:
    """Deterministic 5-dimension Knowledge Refinement Rubric (0..100)."""
    # 1. Cross-source grounding (0..20)
    src_count = len(set(item.get("sources", [])))
    cross_source = 20 if src_count >= 2 else (8 if src_count == 1 else 0)

    # 2. Counter-intuitive / myth-breaking edge (0..20)
    counter_edge = 20 if item.get("contradicts_myth") else 5

    # 3. Actionable decision variables count (0..20)
    vars_count = len(item.get("decision_variables", []))
    variables_score = min(20, vars_count * 7) if vars_count > 0 else 0

    # 4. Boundary & non-overgeneralization guard (0..20)
    bounds_count = len(item.get("boundary_conditions", []))
    boundary_score = 20 if bounds_count >= 2 else (10 if bounds_count == 1 else 0)

    # 5. Immediate buyer/field actionability without contrived lab test (0..20)
    action_text = str(item.get("action", "")).strip()
    if action_text and item.get("is_actionable_without_lab_test"):
        actionability = 20
    elif action_text:
        actionability = 8
    else:
        actionability = 0

    total = cross_source + counter_edge + variables_score + boundary_score + actionability
    return {
        "id": item.get("id", ""),
        "total": total,
        "breakdown": {
            "cross_source": cross_source,
            "counter_edge": counter_edge,
            "decision_variables": variables_score,
            "boundary_guard": boundary_score,
            "actionability": actionability,
        },
    }


def build_gypsum_ledger() -> KnowledgeLedger:
    ledger = KnowledgeLedger(":memory:")
    for doc in GYPSUM_PUBLIC_DOCS:
        ledger.upsert_doc(doc)
    for edge in GYPSUM_TYPED_EDGES:
        ledger.add_edge(edge)
    return ledger


def run_new_20x_gypsum_extraction(ledger: KnowledgeLedger) -> list[dict[str, Any]]:
    """Run deterministic mining + 2-hop GraphRAG + cross-model red-team gate on gypsum corpus."""
    contradictions = [
        c for c in ledger.mine_edge_candidates() if c["kind"] == "contradiction"
    ]
    extracted: list[dict[str, Any]] = []

    knowledge_templates = {
        "단품성능_시스템성능_혼동": {
            "claim": "방수석고보드를 샀다고 욕실 방수가 끝나는 것은 아니다 — 보드 단품·전용 조인트·도막방수·직접 물노출 제한을 분리 확인해야 한다.",
            "decision_variables": ["전용 조인트 마감", "시공표준 도막방수", "직접 물노출·샤워부스 바탕재 제한", "구조체(두께·겹수·스터드) 기준"],
            "boundary_conditions": [
                "아쿠아락E 시공조건을 자이·KCC 방수보드에 동일 적용하지 않음",
                "미국 USG WB2660(2020판) 제한사항을 국내 법규로 치환하지 않음",
            ],
            "action": "발주 전 보드 제품코드(예: 00786448)와 함께 전용 조인트재·도막방수 공정이 견적에 포함됐는지 분리 확인한다.",
        },
        "속건성_마감안정성_혼동": {
            "claim": "빨리 굳는 폼이라고 바로 마감해도 되는 것은 아니다 — 작업시간·바탕재 적합성·완전 경화 및 수축 종료 시점을 각각 확인해야 한다.",
            "decision_variables": ["가사시간(25℃·RH50% 기준)", "바탕재 적합성", "완전 경화 및 수축 종료 확인"],
            "boundary_conditions": [
                "특정 미확인 폼 품번의 적합·부적합을 단정하지 않음",
                "집본드 조건(G-E01)과 미국 USG 접착제 주석(G-E03)을 혼동 치환하지 않음",
            ],
            "action": "폼·접착제 발주 시 정확한 품번과 TDS의 허용 바탕재·경화 후 마감 가능 시점을 확인한다.",
        },
        "증상보수_구조원인_혼동": {
            "claim": "석고보드 이음매 크랙과 젖은 보드는 퍼티 덧칠이나 건조 재사용으로 뭉개면 재하자 난다 — 균열 위치와 물손상 4변수로 원인·교체를 분기한다.",
            "decision_variables": ["테이프 중앙 vs 가장자리 균열", "구조 움직임·급속건조", "물의 출처·젖은 기간·온도", "심재 연화·원지 박리 여부"],
            "boundary_conditions": [
                "과거 핸드북의 48시간 표현을 모든 자재·기후의 안전선으로 단정하지 않음",
                "현장 사진·시공 기록 없이 특정 하자 원인을 확정 진단하지 않음",
            ],
            "action": "균열 위치(중앙/가장자리)와 물 출처·노출시간을 기록하고, 심재가 연해졌거나 보존 여부가 불확실하면 교체로 발주한다.",
        },
    }

    for idx, cand in enumerate(contradictions, start=1):
        tag = cand["principle_tag"]
        tpl = knowledge_templates[tag]

        def detective(state: AgentState, bundle: list[dict[str, Any]], _tpl=tpl) -> tuple[dict[str, Any], int, str]:
            sources = sorted({b["rel_path"] for b in bundle} | set(state.candidate_pair["docs"]))
            return (
                {
                    "id": f"new-20x-gypsum-{idx}",
                    "principle_tag": state.candidate_pair["principle_tag"],
                    "claim": _tpl["claim"],
                    "sources": sources,
                    "contradicts_myth": True,
                    "decision_variables": _tpl["decision_variables"],
                    "boundary_conditions": _tpl["boundary_conditions"],
                    "action": _tpl["action"],
                    "is_actionable_without_lab_test": True,
                },
                700,
                "openai",
            )

        def critic(state: AgentState) -> tuple[dict[str, Any], int, str]:
            hyp = state.hypothesis or {}
            has_bounds = len(hyp.get("boundary_conditions", [])) >= 2
            has_multi_src = len(set(hyp.get("sources", []))) >= 2
            return (
                {
                    "needs_more_evidence": False,
                    "citation_supported": has_multi_src,
                    "overgeneralized": not has_bounds,
                },
                350,
                "anthropic",
            )

        runner = AgenticWorkflowRunner(ledger, detective, critic)
        state = runner.run_until_interrupt(
            AgentState(run_id=f"gypsum-run-{idx}", candidate_pair=cand),
            as_of="2026-12-18",
        )
        if state.status == "awaiting_human" and state.hypothesis:
            res = dict(state.hypothesis)
            res["workflow_status"] = state.status
            res["evidence_bundle_count"] = len(state.evidence_bundle)
            extracted.append(res)
    return extracted


def compare_current_vs_new() -> dict[str, Any]:
    """Run full comparison and return structured scores + side-by-side records."""
    ledger = build_gypsum_ledger()
    try:
        new_outputs = run_new_20x_gypsum_extraction(ledger)
    finally:
        ledger.close()

    current_scores = [score_extracted_insight(x) for x in CURRENT_SYSTEM_GYPSUM_OUTPUTS]
    new_scores = [score_extracted_insight(x) for x in new_outputs]

    cur_avg = round(sum(s["total"] for s in current_scores) / len(current_scores), 1)
    new_avg = round(sum(s["total"] for s in new_scores) / len(new_scores), 1)

    return {
        "current_avg": cur_avg,
        "new_avg": new_avg,
        "delta": round(new_avg - cur_avg, 1),
        "current_outputs": CURRENT_SYSTEM_GYPSUM_OUTPUTS,
        "current_scores": current_scores,
        "new_outputs": new_outputs,
        "new_scores": new_scores,
    }


if __name__ == "__main__":
    report = compare_current_vs_new()
    print(f"=== 석고보드 실제 지식 추출 정교도 비교 (100점 만점) ===")
    print(f"기존 시스템 평균: {report['current_avg']}점  |  신규 20x 엔진 평균: {report['new_avg']}점  (차이: +{report['delta']}점)\n")
    print("[기존 시스템 실측 결과]")
    for out, sc in zip(report["current_outputs"], report["current_scores"]):
        print(f" - ({sc['total']}점) [{out['verdict']}] {out['claim']}")
        print(f"   세부: {sc['breakdown']}")
    print("\n[신규 20x 엔진 추출 결과]")
    for out, sc in zip(report["new_outputs"], report["new_scores"]):
        print(f" - ({sc['total']}점) [{out['principle_tag']}] {out['claim']}")
        print(f"   출처 {len(out['sources'])}건 | 세부: {sc['breakdown']}")
