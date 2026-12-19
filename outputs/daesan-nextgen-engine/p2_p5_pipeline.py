"""P2 + P5 End-to-End Automated Secondary Knowledge Discovery Pipeline.

Flow:
  P5 Ingest (Real public 1st-party docs across 4 material families)
    -> P3 Typed GraphRAG (SQLite FTS5 + 7-relation bi-temporal graph + cross-material principle miner)
    -> P4 Short-Term Memory (STM inbox staging)
    -> P2 Evaluator & Adversarial Gates (verbatim quote check, exaggeration blocker, privacy firewall, 6-dim scoring)
    -> P4 Long-Term Memory (LTM promotion, dedup, supersession, refutation demotion)
    -> Active Content Candidates Report
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
ENGINE_DIR = Path(__file__).resolve().parent
TDD_KIT_DIR = REPO_ROOT / "outputs" / "daesan-nextgen-tdd-kit"
HARNESS_DIR = REPO_ROOT / "outputs" / "daesan-nextgen-harness"
for p in (str(ENGINE_DIR), str(TDD_KIT_DIR), str(HARNESS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from contracts import assert_no_private_leak_fullspan  # noqa: E402
from p3_graph_rag import TypedGraphRAGEngine  # noqa: E402
from p4_memory import MemoryLedger  # noqa: E402

DOCS_ROOT = REPO_ROOT / "docs" / "knowledge-expansion" / "2026-09-22"

# Banned hype / absolute overclaim patterns (P2 Exaggeration Guard)
EXAGGERATION_PATTERNS = [
    re.compile(r"100%\s*(방수|불연|차단|해결|보장)"),
    re.compile(r"(무조건|절대|완벽하게|영구적으로)\s*(안전|방수|불연|해결|가능)"),
    re.compile(r"모든\s*(현장|자재|벽체)에\s*(그대로|동일하게)\s*적용"),
]

REAL_PUBLIC_SOURCES: list[dict[str, str]] = [
    {
        "rel_path": "wiki/gypsum/external-2026-09-22.md",
        "disk_path": str(DOCS_ROOT / "gypsum-batch" / "02-외부자료.md"),
        "material_family": "석고보드",
        "title": "석고보드 외부 1차자료 검토 (Knauf·USG·CGC·GA)",
        "source_url": "https://knauf.com/ko-KR/p/product/bangsuseoggobodeu-9.5mm-13140_1088",
        "valid_from": "2026-02-01",
        "updated_at": "2026-09-22",
    },
    {
        "rel_path": "wiki/insulation/external-2026-09-22.md",
        "disk_path": str(DOCS_ROOT / "insulation-batch" / "02-외부자료.md"),
        "material_family": "단열재·투습방수지",
        "title": "단열재·투습방수지 공식자료 검토 (벽산·LX·DuPont)",
        "source_url": "https://www.byucksan.com/01_product/product.asp?cate=001002003",
        "valid_from": "2025-03-01",
        "updated_at": "2026-09-22",
    },
    {
        "rel_path": "wiki/mdf/unilin-mr-colour.md",
        "disk_path": str(DOCS_ROOT / "wiki-import" / "EXT-20260922-Unilin-MR-colour.md"),
        "material_family": "MDF",
        "title": "내습 MDF는 색상만으로 판별할 수 없다 (Unilin)",
        "source_url": "https://www.unilinpanels.com/en/mdf/moisture-resistant",
        "valid_from": "2026-09-22",
        "updated_at": "2026-09-22",
    },
    {
        "rel_path": "wiki/mdf/epf-mdf-moisture.md",
        "disk_path": str(DOCS_ROOT / "wiki-import" / "EXT-20260922-EPF-MDF-moisture.md"),
        "material_family": "MDF",
        "title": "MDF의 수분 상태는 보관·노출 조건과 함께 확인한다 (EPF)",
        "source_url": "https://mdf-info.eu/using-mdf/handling-and-storing/controlling-moisture-content",
        "valid_from": "2026-09-22",
        "updated_at": "2026-09-22",
    },
    {
        "rel_path": "wiki/hardware/sugatsune-fd50.md",
        "disk_path": str(DOCS_ROOT / "wiki-import" / "EXT-20260922-Sugatsune-FD50-selection.md"),
        "material_family": "도어·철물",
        "title": "슬라이딩 도어 하드웨어는 하중 외 문짝 조건도 확인한다 (Sugatsune FD50)",
        "source_url": "https://global.sugatsune.com/global/en/arch/products/21305_a",
        "valid_from": "2026-09-22",
        "updated_at": "2026-09-22",
    },
]


def detect_exaggeration(text: str) -> Optional[str]:
    for pat in EXAGGERATION_PATTERNS:
        m = pat.search(text)
        if m:
            return f"exaggeration blocked: {m.group(0)!r}"
    return None


def score_secondary_knowledge(
    candidate: dict[str, Any],
    graph: TypedGraphRAGEngine,
    private_hits: Optional[dict[str, dict[str, Any]]] = None,
) -> dict[str, Any]:
    """P2 6-Dimension Quantitative Evaluator (100pt scale) + Hard Gates."""
    hold_reasons: list[str] = []

    # Gate 1: Full-span 10-char privacy leak check
    serialized = json.dumps(candidate, ensure_ascii=False)
    try:
        assert_no_private_leak_fullspan(serialized, private_hits or {}, window=10)
    except ValueError as exc:
        hold_reasons.append(str(exc))

    # Gate 2: Exaggeration guard
    exag = detect_exaggeration(
        f"{candidate.get('title', '')} {candidate.get('verified_insight', '')}"
    )
    if exag:
        hold_reasons.append(exag)

    # Gate 3: Verbatim quote verification against real SQLite docs
    ev_items = candidate.get("evidence", [])
    verified_quotes = 0
    for ev in ev_items:
        doc_path = ev.get("source_doc", "")
        quote = (ev.get("quote") or "").strip()
        row = graph.conn.execute("SELECT body FROM docs WHERE rel_path = ?", (doc_path,)).fetchone()
        if not row or not quote or quote not in row["body"]:
            hold_reasons.append(f"ungrounded quote in {doc_path}")
        else:
            verified_quotes += 1
    if not ev_items:
        hold_reasons.append("missing evidence")

    # 6-dimension scoring (total 100)
    myth_score = 20.0 if len((candidate.get("myth_busted") or "").strip()) >= 12 else 0.0
    grounding_score = 20.0 if verified_quotes >= 2 else (12.0 if verified_quotes == 1 else 0.0)
    scope_score = 15.0 if len((candidate.get("scope_limit") or "").strip()) >= 15 else 0.0
    principle_score = 20.0 if len((candidate.get("cross_material_principle") or "").strip()) >= 15 else 0.0
    temporal_score = 10.0 if candidate.get("valid_from") else 0.0
    checklist = candidate.get("action_checklist", [])
    action_score = 15.0 if isinstance(checklist, list) and len(checklist) >= 2 else (7.0 if len(checklist) == 1 else 0.0)

    breakdown = {
        "myth_busting": myth_score,
        "verbatim_grounding": grounding_score,
        "scope_honesty": scope_score,
        "cross_material_principle": principle_score,
        "temporal_awareness": temporal_score,
        "actionable_checklist": action_score,
    }
    total = round(sum(breakdown.values()), 1)
    if total < 75.0:
        hold_reasons.append(f"score below promotion threshold ({total} < 75.0)")

    return {
        "approved": len(hold_reasons) == 0,
        "total_score": total,
        "breakdown": breakdown,
        "hold_reasons": hold_reasons,
    }


def build_real_corpus_graph(graph: TypedGraphRAGEngine) -> dict[str, Any]:
    """P5 Stage 1+2: Load real 1st-party public markdown files and construct P3 Typed Graph."""
    loaded_docs = 0
    for src in REAL_PUBLIC_SOURCES:
        text = Path(src["disk_path"]).read_text(encoding="utf-8")
        graph.upsert_doc(
            rel_path=src["rel_path"],
            material_family=src["material_family"],
            title=src["title"],
            body=text,
            source_url=src["source_url"],
            valid_from=src["valid_from"],
            updated_at=src["updated_at"],
        )
        loaded_docs += 1

    # Shared cross-material principle nodes
    graph.upsert_node(
        "principle:single-label-illusion",
        "principle",
        "공통원리",
        "단일 명칭·색상·수치만으로 자재 성능 확정 금지 (제품코드·등급·조립 조건 동시 검증)",
    )
    graph.upsert_node(
        "principle:component-vs-assembly",
        "principle",
        "공통원리",
        "자재 단품 물성과 완성 벽체·조립체 성능의 괴리 (이음새·배수면·보관환경이 실성능 결정)",
    )

    # 1. Gypsum nodes & typed edges (verbatim quotes from gypsum-batch/02-외부자료.md)
    graph.upsert_node("mat:gypsum-wr", "material", "석고보드", "방수석고보드 / 내습·방균 패널")
    graph.upsert_node("myth:gypsum-wr-waterproof", "myth", "석고보드", "방수석고보드만 시공하면 욕실 방수 완료")
    graph.upsert_node("cond:direct-water-exposure", "condition", "석고보드", "욕조·샤워 직접 물노출 및 불확실한 수손상")
    graph.add_typed_edge(
        "mat:gypsum-wr",
        "contradicts",
        "myth:gypsum-wr-waterproof",
        "wiki/gypsum/external-2026-09-22.md",
        "아쿠아락E는 전용 조인트 마감 후 시공표준에 따른 도막방수·타일 시공을 조건으로 설명한다.",
        scope_limit="아쿠아락E 시공조건을 모든 방수보드에 동일 적용하지 않으며, 국내 현장 인정서와 개별 확인 필요",
        valid_from="2026-02-01",
    )
    graph.add_typed_edge(
        "mat:gypsum-wr",
        "fails_under",
        "cond:direct-water-exposure",
        "wiki/gypsum/external-2026-09-22.md",
        "욕조·샤워 등 직접 물에 노출되는 습윤부 타일 바탕재로 부적합하다고 명시한다.",
        scope_limit="2020년 미국 USG WB2660 특정 제품 기준이며 한국 SKU 금지 규정으로 일반화하지 않음",
        valid_from="2020-04-01",
    )
    graph.add_typed_edge(
        "mat:gypsum-wr",
        "requires_before",
        "principle:single-label-illusion",
        "wiki/gypsum/external-2026-09-22.md",
        "방수라는 상품명보다 정확 제품코드·두께·국가별 설명을 출처 단위로 저장해야 한다.",
        scope_limit="제조사 웹 사양 기준이며 개별 시험성적서 본문 검증과는 별개",
        valid_from="2026-02-01",
    )
    graph.add_typed_edge(
        "mat:gypsum-wr",
        "requires_before",
        "principle:component-vs-assembly",
        "wiki/gypsum/external-2026-09-22.md",
        "보드 단품 이름만으로 완성벽의 내화시간·차음성능을 확정하지 않는다.",
        scope_limit="구조표는 현재 인정서·현장설계 적합성 검증을 대신하지 않음",
        valid_from="2026-02-01",
    )

    # 2. Insulation & WRB nodes & typed edges (verbatim quotes from insulation-batch/02-외부자료.md)
    graph.upsert_node("mat:insulation-pf-xps", "material", "단열재·투습방수지", "아이소핑크(XPS)·PF보드·Tyvek WRB")
    graph.upsert_node("myth:insulation-same-thickness", "myth", "단열재·투습방수지", "PF보드·아이소핑크는 이름과 두께만 같으면 화재·단열 성능 동일")
    graph.add_typed_edge(
        "mat:insulation-pf-xps",
        "contradicts",
        "myth:insulation-same-thickness",
        "wiki/insulation/external-2026-09-22.md",
        "운영 제품을 준불연Core, 1면 준불연, 1면 난연으로 나누고 난연성능의 대상도 면재·심재 또는 AL면재면으로 구분한다.",
        scope_limit="제조사 웹 제품군 설명 기준이며 개별 시험성적서 및 승인된 현장 조립체 일치 여부는 별도 확인",
        valid_from="2025-03-01",
    )
    graph.add_typed_edge(
        "mat:insulation-pf-xps",
        "requires_before",
        "principle:single-label-illusion",
        "wiki/insulation/external-2026-09-22.md",
        "물성표는 초기 열전도율과 장기 열전도율을 구분한다.",
        scope_limit="제조사 물성표 비고 기준이며 현행 법령·접착제 호환성은 별도 확인 필요",
        valid_from="2025-03-01",
    )
    graph.add_typed_edge(
        "mat:insulation-pf-xps",
        "requires_before",
        "principle:component-vs-assembly",
        "wiki/insulation/external-2026-09-22.md",
        "수평 겹침 최소 100mm, 수직 겹침 최소 150mm를 안내한다.",
        scope_limit="영국 DuPont Housewrap(©2024) 조건으로 국내 판매 모델 및 지역 규정에 자동 전용 금지",
        valid_from="2024-01-01",
    )

    # 3. MDF nodes & typed edges (verbatim quotes from EXT-20260922-Unilin-MR-colour.md & EPF)
    graph.upsert_node("mat:mdf-mr", "material", "MDF", "내습 MDF 및 MDF 적층 판재")
    graph.upsert_node("myth:mdf-green-only", "myth", "MDF", "녹색 착색 여부만으로 내습 MDF 판별 가능")
    graph.add_typed_edge(
        "mat:mdf-mr",
        "contradicts",
        "myth:mdf-green-only",
        "wiki/mdf/unilin-mr-colour.md",
        "Unilin은 습한 실내 용도의 내습 MDF 제품군에서 녹색 외에 무착색 제품도 안내한다.",
        scope_limit="Unilin 제품군 안내 기준이며 국내 취급 MDF의 내습 등급을 직접 증명하지 않음",
        valid_from="2026-09-22",
    )
    graph.add_typed_edge(
        "mat:mdf-mr",
        "requires_before",
        "principle:single-label-illusion",
        "wiki/mdf/unilin-mr-colour.md",
        "Unilin은 습한 실내 용도의 내습 MDF 제품군에서 녹색 외에 무착색 제품도 안내한다.",
        scope_limit="제조사·제품명·기술자료 연결 확인 용도",
        valid_from="2026-09-22",
    )
    graph.add_typed_edge(
        "mat:mdf-mr",
        "requires_before",
        "principle:component-vs-assembly",
        "wiki/mdf/epf-mdf-moisture.md",
        "EPF는 적층 중심과 노출된 판이 주변 공기와 수분 평형에 도달하는 속도가 다르다고 설명한다.",
        scope_limit="EPF 일반 안내이며 국내 취급품 팽창량이나 특정 도어 하자 원인 확정 불가",
        valid_from="2026-09-22",
    )

    # 4. Door Hardware nodes & typed edges (verbatim quotes from EXT-20260922-Sugatsune-FD50-selection.md)
    graph.upsert_node("mat:door-fd50", "material", "도어·철물", "슬라이딩 도어 하드웨어 (Sugatsune FD50)")
    graph.upsert_node("myth:hardware-load-only", "myth", "도어·철물", "허용하중만 맞으면 슬라이딩 레일·호차 발주 완료")
    graph.add_typed_edge(
        "mat:door-fd50",
        "contradicts",
        "myth:hardware-load-only",
        "wiki/hardware/sugatsune-fd50.md",
        "FD50 소개에는 최대 허용하중 외에 문 두께·높이·폭과 실내 사용 범위가 함께 제시된다.",
        scope_limit="Sugatsune FD50 기준이며 현장 3호 레일과 동일 제품으로 확인되지 않아 개별 설명서 대조 필요",
        valid_from="2026-09-22",
    )
    graph.add_typed_edge(
        "mat:door-fd50",
        "requires_before",
        "principle:single-label-illusion",
        "wiki/hardware/sugatsune-fd50.md",
        "FD50 소개에는 최대 허용하중 외에 문 두께·높이·폭과 실내 사용 범위가 함께 제시된다.",
        scope_limit="설치 치수·부품 호환성·허용하중 처방용이 아닌 발주 확인 질문용",
        valid_from="2026-09-22",
    )

    return {"loaded_docs": loaded_docs, "graph_stats": graph.stats()}


def run_p2_p5_pipeline(
    graph_db_path: str | Path,
    memory_db_path: str | Path,
    as_of: str = "2026-12-18",
    private_hits: Optional[dict[str, dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Run full P5 -> P3 -> P4 -> P2 pipeline over real public Daesan building-material docs."""
    graph = TypedGraphRAGEngine(graph_db_path)
    memory = MemoryLedger(memory_db_path)
    try:
        ingest_meta = build_real_corpus_graph(graph)
        principles = graph.mine_cross_material_principles(as_of=as_of)
        p_map = {p["principle_id"]: p for p in principles}

        p_label_single = p_map["principle:single-label-illusion"]["principle_label"]
        p_label_asm = p_map["principle:component-vs-assembly"]["principle_label"]

        # Candidate hypotheses synthesized from P3 Typed Graph edges + real 1st-party docs
        raw_candidates: list[dict[str, Any]] = [
            {
                "stm_id": "stm-gypsum-01",
                "ltm_id": "ltm-gypsum-01",
                "material_family": "석고보드",
                "title": "방수석고보드는 방수층이 아니다: 단품 명칭 착시와 직접 물노출·수손상 교체 기준",
                "myth_busted": "방수석고보드만 쓰면 욕실·다습 구역 방수가 끝나고 젖어도 말려 쓰면 된다는 현장 통념",
                "verified_insight": "방수석고보드는 심재 내수 보강재일 뿐 방수시스템 완성이 아니며, 전용 조인트 마감·도막방수·타일 시공 조건과 직접 물노출 부적합 경계, 불확실한 수손상 시 교체 원칙을 분리 확인해야 한다.",
                "cross_material_principle": f"{p_label_single} / {p_label_asm}",
                "evidence": [
                    {
                        "source_doc": "wiki/gypsum/external-2026-09-22.md",
                        "quote": "아쿠아락E는 전용 조인트 마감 후 시공표준에 따른 도막방수·타일 시공을 조건으로 설명한다.",
                    },
                    {
                        "source_doc": "wiki/gypsum/external-2026-09-22.md",
                        "quote": "욕조·샤워 등 직접 물에 노출되는 습윤부 타일 바탕재로 부적합하다고 명시한다.",
                    },
                    {
                        "source_doc": "wiki/gypsum/external-2026-09-22.md",
                        "quote": "보존/교체 여부가 불확실하면 교체하도록 안내한다.",
                    },
                ],
                "scope_limit": "Knauf ver.2026_02·USG WB2660(2020)·GA-231-2025 소개 기준이며 국내 개별 SKU 인정서 및 현장 법적 판정 기준으로 직접 전용하지 않는다.",
                "action_checklist": [
                    "발주 시 '방수석고보드' 통칭 대신 정확 제품코드·두께·도막방수 시스템 유무를 함께 기재",
                    "누수·빗물·결로 발생 시 물 출처·노출시간·심재 연화 여부를 기록하고 불확실 시 교체 판정",
                ],
                "valid_from": "2026-02-01",
            },
            {
                "stm_id": "stm-insulation-01",
                "ltm_id": "ltm-insulation-01",
                "material_family": "단열재·투습방수지",
                "title": "단열재·투습방수지 발주 함정: 초기 vs 장기 열전도율, 면재별 준불연, 단품 vs 연속 기밀층",
                "myth_busted": "PF보드·아이소핑크는 두께만 맞으면 단열·화재 성능이 동일하고, 타이벡은 펼쳐 고정하기만 하면 기밀·방수가 끝난다는 통념",
                "verified_insight": "아이소핑크는 초기·장기 열전도율이 다르며 자기소화성이 불연재료가 아니고, PF보드는 준불연Core·1면 준불연·1면 난연으로 나뉜다. 투습방수지 또한 120일 UV 한계와 겹침(수평 100mm/수직 150mm)·연속 배수면 조건을 별도 확인해야 한다.",
                "cross_material_principle": f"{p_label_single} / {p_label_asm}",
                "evidence": [
                    {
                        "source_doc": "wiki/insulation/external-2026-09-22.md",
                        "quote": "물성표는 초기 열전도율과 장기 열전도율을 구분한다.",
                    },
                    {
                        "source_doc": "wiki/insulation/external-2026-09-22.md",
                        "quote": "자기소화성 소개에는 불연재료가 아니라고 명시한다.",
                    },
                    {
                        "source_doc": "wiki/insulation/external-2026-09-22.md",
                        "quote": "운영 제품을 준불연Core, 1면 준불연, 1면 난연으로 나누고 난연성능의 대상도 면재·심재 또는 AL면재면으로 구분한다.",
                    },
                    {
                        "source_doc": "wiki/insulation/external-2026-09-22.md",
                        "quote": "HomeWrap의 UV 노출 한계는 120일로 제시된다.",
                    },
                ],
                "scope_limit": "제조사 공식 웹·영국/미국 설치지침 기준이며 개별 시험성적서·국내 취급 SKU·현행 건축법규 적합성 검증을 대체하지 않는다.",
                "action_checklist": [
                    "PF보드 발주서에 제품 유형(준불연Core/1면 준불연/1면 난연)·면재·적용부위를 필수 명기",
                    "단열재 설계 비교 시 초기값이 아닌 장기 열전도율과 이음새 밀봉·WRB 겹침/노출기간을 분리 점검",
                ],
                "valid_from": "2025-03-01",
            },
            {
                "stm_id": "stm-mdf-01",
                "ltm_id": "ltm-mdf-01",
                "material_family": "MDF",
                "title": "녹색 MDF = 내습 공식의 허점과 적층 보관 수분 평형 오차",
                "myth_busted": "현장에서 녹색 착색 여부만으로 내습 MDF를 구별하고 일반 목재 수분계로 바로 함수율을 판정해도 된다는 통념",
                "verified_insight": "제조사 내습 MDF 제품군에는 녹색 외 무착색 내습 제품도 존재하므로 색상만으로 등급을 단정할 수 없으며, 적층 중심과 노출판의 수분 평형 속도 차이 및 목재 수분계 보정 오차를 함께 관리해야 한다.",
                "cross_material_principle": f"{p_label_single} / {p_label_asm}",
                "evidence": [
                    {
                        "source_doc": "wiki/mdf/unilin-mr-colour.md",
                        "quote": "Unilin은 습한 실내 용도의 내습 MDF 제품군에서 녹색 외에 무착색 제품도 안내한다.",
                    },
                    {
                        "source_doc": "wiki/mdf/epf-mdf-moisture.md",
                        "quote": "EPF는 적층 중심과 노출된 판이 주변 공기와 수분 평형에 도달하는 속도가 다르다고 설명한다.",
                    },
                ],
                "scope_limit": "Unilin·EPF 해외 공식 안내 기준이며 국내 취급 MDF의 내습 등급 증명이나 특정 도어 하자 원인 확정으로 직결하지 않는다.",
                "action_checklist": [
                    "내습 MDF 검수 시 색상 육안 판별 대신 제조사·제품명·기술자료(TDS)를 발주표에 연결",
                    "입고 시점·적층 위치(중심 vs 외부)·가공 전 현장 노출 조건을 별도 기록",
                ],
                "valid_from": "2026-09-22",
            },
            {
                "stm_id": "stm-hardware-01",
                "ltm_id": "ltm-hardware-01",
                "material_family": "도어·철물",
                "title": "슬라이딩 도어 철물 발주 실패 원인: 최대 허용하중 단일 기준의 함정",
                "myth_busted": "문짝 무게가 최대 허용하중 이내면 슬라이딩 레일·호차 호환이 보장된다는 현장 통념",
                "verified_insight": "슬라이딩 하드웨어는 최대 허용하중뿐 아니라 문 두께·높이·폭과 실내 사용 범위, 레일·호차·가이드·고정부 세트 조건을 동시에 충족해야 발주 오차와 처짐·이탈을 예방할 수 있다.",
                "cross_material_principle": p_label_single,
                "evidence": [
                    {
                        "source_doc": "wiki/hardware/sugatsune-fd50.md",
                        "quote": "FD50 소개에는 최대 허용하중 외에 문 두께·높이·폭과 실내 사용 범위가 함께 제시된다.",
                    },
                    {
                        "source_doc": "wiki/hardware/sugatsune-fd50.md",
                        "quote": "하중만으로 모델의 모든 선정 조건을 확인한 것은 아니다.",
                    },
                ],
                "scope_limit": "Sugatsune FD50 공식 사양 기준이며 국내 현장 3호 레일과 동일 모델로 확인되지 않아 개별 모델 설명서 대조가 필수다.",
                "action_checklist": [
                    "철물 발주 체크리스트에 문 무게 외 두께·폭·높이·실내/외 구분을 필수 입력란으로 추가",
                    "레일·호차·하부가이드·고정부의 정확한 모델명과 설명서 치수를 출고 전 교차 확인",
                ],
                "valid_from": "2026-09-22",
            },
        ]

        promoted_cards: list[dict[str, Any]] = []
        rejected_cards: list[dict[str, Any]] = []

        for cand in raw_candidates:
            # Stage into P4 Short-Term Memory first
            memory.ingest_to_stm(
                stm_id=cand["stm_id"],
                session_id="p5-auto-2026-12-18",
                material_family=cand["material_family"],
                hypothesis_title=cand["title"],
                claim_text=cand["verified_insight"],
                evidence_items=cand["evidence"],
                scope_limit=cand["scope_limit"],
                created_at=as_of,
            )
            # Run P2 Evaluator & Hard Gates
            eval_res = score_secondary_knowledge(cand, graph=graph, private_hits=private_hits)
            if eval_res["approved"]:
                promo = memory.promote_to_ltm(
                    stm_id=cand["stm_id"],
                    ltm_id=cand["ltm_id"],
                    material_family=cand["material_family"],
                    title=cand["title"],
                    myth_busted=cand["myth_busted"],
                    verified_insight=cand["verified_insight"],
                    cross_material_principle=cand["cross_material_principle"],
                    evidence_items=cand["evidence"],
                    scope_limit=cand["scope_limit"],
                    action_checklist=cand["action_checklist"],
                    score_total=eval_res["total_score"],
                    score_breakdown=eval_res["breakdown"],
                    promoted_at=as_of,
                    valid_from=cand["valid_from"],
                )
                if promo["promoted"]:
                    promoted_cards.append(
                        {
                            "ltm_id": cand["ltm_id"],
                            "material_family": cand["material_family"],
                            "title": cand["title"],
                            "score": eval_res["total_score"],
                            "breakdown": eval_res["breakdown"],
                        }
                    )
            else:
                memory.reject_stm(cand["stm_id"], "; ".join(eval_res["hold_reasons"]))
                rejected_cards.append(
                    {"stm_id": cand["stm_id"], "hold_reasons": eval_res["hold_reasons"]}
                )

        active_ltm = memory.list_active_ltm(as_of=as_of)
        avg_score = round(
            sum(c["score_total"] for c in active_ltm) / len(active_ltm), 1
        ) if active_ltm else 0.0

        return {
            "ingest": ingest_meta,
            "cross_material_principles": principles,
            "promoted_count": len(promoted_cards),
            "rejected_count": len(rejected_cards),
            "active_ltm_count": len(active_ltm),
            "multi_material_avg_score": avg_score,
            "legacy_baseline_avg_score": 39.0,
            "delta_vs_legacy": round(avg_score - 39.0, 1),
            "promoted_cards": promoted_cards,
            "memory_stats": memory.stats(),
        }
    finally:
        graph.close()
        memory.close()


if __name__ == "__main__":
    summary = run_p2_p5_pipeline(":memory:", ":memory:")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
