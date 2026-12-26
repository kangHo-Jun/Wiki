"""Autonomous Zero-Hardcoding Miner for Daesan Public 1st-Party Material Corpus (Hardened).

Automatically parses all 9 public building-material spec files under
`docs/knowledge-expansion/2026-09-22/` (or falls back to bundled `public_fixtures.json`
on clean Git clones where untracked local docs are absent):
  - ZERO forced principle linking (requires >= 2 distinct keyword hits; otherwise unassigned)
  - ZERO silent auto-approval (passing candidates pause at `awaiting_human` until explicit human review)
  - Strict semantic claim<->quote entailment + novelty/duplicate filtering
  - Honest metrics only (no hardcoded 39.0 legacy baseline or unverified deltas)
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
ENGINE_DIR = Path(__file__).resolve().parent
DOCS_ROOT = REPO_ROOT / "docs" / "knowledge-expansion" / "2026-09-22"
BUNDLED_FIXTURES_PATH = ENGINE_DIR / "public_fixtures.json"

for p in (str(ENGINE_DIR),):
    if p not in sys.path:
        sys.path.insert(0, p)

from llm_orchestrator import (  # noqa: E402
    AutonomousDiscoveryGraph,
    OfflineCriticProvider,
    OfflineDetectiveProvider,
)
from p3_graph_rag import TypedGraphRAGEngine  # noqa: E402
from p4_memory import MemoryLedger  # noqa: E402
from semantic_verifier import compute_candidate_content_hash  # noqa: E402

CORPUS_MANIFEST: list[dict[str, str]] = [
    {"rel_path": "wiki/gypsum/02-external.md", "disk_path": str(DOCS_ROOT / "gypsum-batch" / "02-외부자료.md"), "family": "석고보드"},
    {"rel_path": "wiki/insulation/02-external.md", "disk_path": str(DOCS_ROOT / "insulation-batch" / "02-외부자료.md"), "family": "단열재·투습방수지"},
    {"rel_path": "wiki/adhesive/02-external.md", "disk_path": str(DOCS_ROOT / "adhesive-batch" / "02-외부자료.md"), "family": "접착·실링·폼"},
    {"rel_path": "wiki/timber/02-external.md", "disk_path": str(DOCS_ROOT / "timber-batch" / "02-외부자료.md"), "family": "목재·각재·집성판"},
    {"rel_path": "wiki/coating/02-external.md", "disk_path": str(DOCS_ROOT / "coating-batch" / "02-외부자료.md"), "family": "도료·코팅·오일"},
    {"rel_path": "wiki/deck/02-external.md", "disk_path": str(DOCS_ROOT / "deck-batch" / "02-외부자료.md"), "family": "방부목·데크·외장목"},
    {"rel_path": "wiki/trim/02-external.md", "disk_path": str(DOCS_ROOT / "trim-batch" / "02-외부자료.md"), "family": "몰딩·루바·마감판"},
    {"rel_path": "wiki/hardware/02-external.md", "disk_path": str(DOCS_ROOT / "hardware-batch" / "02-외부자료.md"), "family": "철물·도어하드웨어"},
    {"rel_path": "wiki/hardware/ext-fd50.md", "disk_path": str(DOCS_ROOT / "wiki-import" / "EXT-20260922-Sugatsune-FD50-selection.md"), "family": "철물·도어하드웨어"},
    {"rel_path": "wiki/mdf/ext-unilin-mr.md", "disk_path": str(DOCS_ROOT / "wiki-import" / "EXT-20260922-Unilin-MR-colour.md"), "family": "MDF"},
    {"rel_path": "wiki/mdf/ext-epf-moisture.md", "disk_path": str(DOCS_ROOT / "wiki-import" / "EXT-20260922-EPF-MDF-moisture.md"), "family": "MDF"},
]

PRINCIPLES_DEF: list[dict[str, Any]] = [
    {
        "id": "principle:single-label-illusion",
        "label": "단일 표식·명칭·수치 착시 원리 (제품명·색상·두께·허용하중 단일 값으로 성능 확정 금지)",
        "keywords": ("이름만", "상품명", "두께", "색상만", "하중만", "단일값", "단면", "라벨", "end tag", "제품코드", "수종", "등급", "총길이만", "최소중량", "정격하중", "통칭", "분류만", "허용하중", "녹색", "색상", "열전도율", "준불연", "난연"),
    },
    {
        "id": "principle:component-vs-assembly",
        "label": "단품 물성 vs 완성 조립체 성능 괴리 원리 (이음새·배수면·바탕재·보관환경이 실성능 결정)",
        "keywords": ("완성벽", "조립체", "이음새", "배수", "겹침", "플래싱", "바탕재", "적층", "보관", "수분", "절단면", "기밀", "코킹", "도막방수", "팽창", "수축", "결로", "조인트", "습윤부"),
    },
    {
        "id": "principle:cure-stage-illusion",
        "label": "작업 가능 시점 vs 완전 경화·최종강도 착시 원리 (표면막·절단·재도장 시간과 최종강도 분리)",
        "keywords": ("완전경화", "완전 경화", "완전 경도", "최종강도", "표면막", "절단시간", "절단 약", "재도장", "재하", "가사시간", "속건", "건조시간", "작업시간", "오픈타임", "도장 시점"),
    },
]

SECTION_RE = re.compile(r"^###\s+([A-Z]-E\d+)\s+[—\-]\s+(.+)$", re.MULTILINE)


def _extract_labeled_text(block: str, labels: tuple[str, ...]) -> str:
    for line in block.splitlines():
        stripped = line.strip()
        for lb in labels:
            pat = rf"^[-*]?\s*\**{re.escape(lb)}\**\s*[:：]\s*\**(.+)$"
            m = re.match(pat, stripped)
            if m:
                val = m.group(1).strip().strip("*")
                if len(val) >= 8:
                    return val
    return ""


def _first_verbatim_sentence(text: str, raw_doc: str) -> str:
    """Return a clean verbatim substring guaranteed to exist in raw_doc."""
    for candidate in re.split(r"(?<=[.다요])\s+", text.strip()):
        c = candidate.strip()
        if len(c) >= 12 and c in raw_doc:
            return c
    if len(text.strip()) >= 12 and text.strip() in raw_doc:
        return text.strip()
    return ""


def _classify_relation(text: str) -> str:
    if any(k in text for k in ("부적합", "제외", "금지", "비권장", "불가", "접착하지 않", "침수", "노출 한계")):
        return "fails_under"
    if any(k in text for k in ("호환", "결합", "조합", "전용")):
        return "incompatible_with"
    if any(k in text for k in ("아니", "다르다", "구분", "단정", "대신", "보장하지 않", "확정하지 않", "없다")):
        return "contradicts"
    return "requires_before"


def _match_principles(text: str, min_hits: int = 2) -> list[dict[str, Any]]:
    """Attach a principle ONLY when >= `min_hits` distinct keywords match. Never force fallback."""
    matched: list[dict[str, Any]] = []
    for p in PRINCIPLES_DEF:
        hits = sum(1 for kw in p["keywords"] if kw in text)
        if hits >= min_hits:
            matched.append(p)
    return matched


def parse_document_items(rel_path: str, family: str, raw_doc: str) -> list[dict[str, Any]]:
    """Zero-hardcoding parser extracting structured grounded items from any Daesan public spec doc."""
    items: list[dict[str, Any]] = []
    matches = list(SECTION_RE.finditer(raw_doc))

    if matches:
        for idx, m in enumerate(matches):
            item_id = m.group(1).strip()
            title = m.group(2).strip()
            start = m.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw_doc)
            block = raw_doc[start:end]

            fact_line = _extract_labeled_text(
                block, ("확인 사실", "확인", "p.1", "p.2")
            )
            if not fact_line:
                for ln in block.splitlines():
                    s = ln.strip()
                    if s and not s.startswith(("#", "-", "|", "**추가")) and len(s) >= 20:
                        fact_line = s
                        break

            quotes: list[str] = []
            if fact_line:
                q1 = _first_verbatim_sentence(fact_line, raw_doc)
                if q1:
                    quotes.append(q1)
            for ln in block.splitlines():
                s = ln.strip()
                if s.startswith("- ") and any(
                    tag in s for tag in ("확인", "p.1:", "p.2:", "p.3:", "확인 사실")
                ):
                    body_part = s.split(":", 1)[-1].strip().strip("*")
                    q2 = _first_verbatim_sentence(body_part, raw_doc)
                    if q2 and q2 not in quotes:
                        quotes.append(q2)
                        if len(quotes) >= 2:
                            break
            if len(quotes) == 1 and fact_line:
                for sent in re.split(r"(?<=[.다])\s+", fact_line):
                    sc = sent.strip()
                    if len(sc) >= 12 and sc not in quotes and sc in raw_doc:
                        quotes.append(sc)
                        break

            interp = _extract_labeled_text(
                block, ("해석", "활용", "활용 판단", "활용·추론", "추가 수집 질문")
            )
            limit = _extract_labeled_text(block, ("한계", "적용 한계"))
            if not limit:
                limit = f"{family} 공개 1차 자료({item_id}) 기준 검토이며 국내 개별 SKU 시험성적서 및 현장 시공 승인을 대체하지 않는다."
            if not interp:
                interp = quotes[0] if quotes else f"{title} — 원문 조건과 현장 변수를 분리 확인해야 한다."

            if quotes:
                items.append(
                    {
                        "item_id": item_id,
                        "family": family,
                        "rel_path": rel_path,
                        "title": title,
                        "quotes": quotes,
                        "interp": interp,
                        "limit": limit,
                        "relation": _classify_relation(f"{title} {fact_line} {interp}"),
                        "principles": _match_principles(f"{title} {fact_line} {interp} {limit}"),
                    }
                )
    else:
        title_m = re.search(r'^title:\s*"?(.+?)"?$', raw_doc, re.MULTILINE)
        id_m = re.search(r'^source_id:\s*"?(.+?)"?$', raw_doc, re.MULTILINE)
        title = title_m.group(1).strip() if title_m else Path(rel_path).stem
        item_id = id_m.group(1).strip() if id_m else Path(rel_path).stem

        def _section_body(heading: str) -> str:
            pat = rf"##\s+{re.escape(heading)}[^\n]*\n+(.*?)(?=\n##\s+|\Z)"
            sm = re.search(pat, raw_doc, re.DOTALL)
            return sm.group(1).strip() if sm else ""

        fact_body = _section_body("원문에서 확인한 내용")
        interp_body = _section_body("활용 제안")
        limit_body = _section_body("적용 한계")
        quotes = []
        for sent in re.split(r"(?<=[.다])\s+", fact_body):
            sc = sent.strip()
            if len(sc) >= 12 and sc in raw_doc:
                quotes.append(sc)
                if len(quotes) >= 2:
                    break
        if quotes:
            items.append(
                {
                    "item_id": item_id,
                    "family": family,
                    "rel_path": rel_path,
                    "title": title,
                    "quotes": quotes,
                    "interp": interp_body or quotes[0],
                    "limit": limit_body or "외부 공식 참고자료이며 국내 취급품 인증이나 하자 원인 확정에 직결하지 않는다.",
                    "relation": _classify_relation(f"{title} {fact_body} {interp_body}"),
                    "principles": _match_principles(f"{title} {fact_body} {interp_body} {limit_body}"),
                }
            )
    return items


def _resolve_corpus_entries(use_bundled_fixtures: bool = False) -> tuple[str, list[dict[str, str]]]:
    """Use local 9-family docs if all exist and not forced; otherwise use bundled public_fixtures.json."""
    if not use_bundled_fixtures and all(Path(e["disk_path"]).exists() for e in CORPUS_MANIFEST):
        entries = []
        for e in CORPUS_MANIFEST:
            entries.append(
                {
                    "rel_path": e["rel_path"],
                    "family": e["family"],
                    "title": f"{e['family']} 공개 1차자료 ({Path(e['disk_path']).name})",
                    "body": Path(e["disk_path"]).read_text(encoding="utf-8"),
                }
            )
        return "local_9family", entries

    data = json.loads(BUNDLED_FIXTURES_PATH.read_text(encoding="utf-8"))
    fixtures = data["documents"] if isinstance(data, dict) else data
    entries = [
        {
            "rel_path": f["rel_path"],
            "family": f.get("family") or f.get("material_family", ""),
            "title": f["title"],
            "body": f["body"],
        }
        for f in fixtures
    ]
    return "bundled_public_fixtures", entries


def run_autonomous_9family_engine(
    graph_db_path: str | Path = ":memory:",
    memory_db_path: str | Path = ":memory:",
    as_of: str = "2026-12-18",
    private_hits: Optional[dict[str, dict[str, Any]]] = None,
    use_bundled_fixtures: bool = False,
    human_reviewer_decisions: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """End-to-end zero-hardcoding run over Daesan public material corpus.

    HITL Enforcement:
      By default (`human_reviewer_decisions=None`), passing candidates pause in
      `awaiting_human` and are NOT promoted to LTM (`promoted_ltm_count == 0`).
      Pass either:
        - `{item_id: {"approved": True/False, "content_hash": "<sha256>"}}` (recommended hash-bound approval), or
        - `{item_id: True/False}` (strict bool; rejected automatically if content changed since prior review/LTM).
    """
    parsed_decisions: dict[str, tuple[bool, Optional[str]]] = {}
    if human_reviewer_decisions is not None:
        if not isinstance(human_reviewer_decisions, dict):
            raise TypeError(
                f"human_reviewer_decisions must be dict[str, bool | dict], got {type(human_reviewer_decisions).__name__}"
            )
        for dec_id, dec_val in human_reviewer_decisions.items():
            if not isinstance(dec_id, str):
                raise TypeError(f"human_reviewer_decisions key must be str, got {type(dec_id).__name__}")
            if isinstance(dec_val, bool):
                parsed_decisions[dec_id] = (dec_val, None)
            elif isinstance(dec_val, dict):
                approved_flag = dec_val.get("approved")
                expected_hash = dec_val.get("content_hash")
                if not isinstance(approved_flag, bool):
                    raise TypeError(
                        f"human_reviewer_decisions[{dec_id!r}]['approved'] must be strict bool, "
                        f"got {type(approved_flag).__name__}: {approved_flag!r}"
                    )
                if not isinstance(expected_hash, str) or not expected_hash.strip():
                    raise TypeError(
                        f"human_reviewer_decisions[{dec_id!r}]['content_hash'] must be non-empty str"
                    )
                parsed_decisions[dec_id] = (approved_flag, expected_hash.strip())
            else:
                raise TypeError(
                    f"human_reviewer_decisions[{dec_id!r}] must be a strict bool (True/False) "
                    f"or {{'approved': bool, 'content_hash': str}}, got {type(dec_val).__name__}: {dec_val!r}"
                )

    t0 = time.perf_counter()
    graph = TypedGraphRAGEngine(graph_db_path)
    memory = MemoryLedger(memory_db_path)
    try:
        corpus_source, entries = _resolve_corpus_entries(use_bundled_fixtures=use_bundled_fixtures)
        for pdef in PRINCIPLES_DEF:
            graph.upsert_node(pdef["id"], "principle", "공통원리", pdef["label"])

        all_items: list[dict[str, Any]] = []
        for entry in entries:
            raw_text = entry["body"]
            graph.upsert_doc(
                rel_path=entry["rel_path"],
                material_family=entry["family"],
                title=entry["title"],
                body=raw_text,
                valid_from="2026-09-22",
                updated_at="2026-09-22",
            )
            parsed = parse_document_items(entry["rel_path"], entry["family"], raw_text)
            all_items.extend(parsed)

            for it in parsed:
                node_id = f"spec:{it['item_id'].lower()}"
                graph.upsert_node(node_id, "spec", it["family"], it["title"])
                for pdef in it["principles"]:
                    graph.add_typed_edge(
                        src_node=node_id,
                        relation=it["relation"],
                        dst_node=pdef["id"],
                        source_doc=it["rel_path"],
                        evidence_quote=it["quotes"][0],
                        scope_limit=it["limit"],
                        valid_from="2026-09-22",
                    )

        mined_principles = graph.mine_cross_material_principles(as_of=as_of)

        seen_published: list[str] = []
        detective = OfflineDetectiveProvider()
        critic = OfflineCriticProvider(graph=graph, existing_published_texts=seen_published)
        orchestrator = AutonomousDiscoveryGraph(
            graph=graph,
            detective=detective,
            critic=critic,
            private_hits=private_hits,
            existing_published_texts=seen_published,
        )

        scores_by_family: dict[str, list[float]] = {}
        awaiting_human_items: list[dict[str, Any]] = []
        held_items: list[dict[str, Any]] = []
        unassigned_principle_count = 0
        support_ratios: list[float] = []
        novelty_scores: list[float] = []

        for it in all_items:
            if not it["principles"]:
                unassigned_principle_count += 1
            p_labels = " / ".join(p["label"] for p in it["principles"])
            # Keep inference strictly separated from verbatim quotes (no artificial quote prepending)
            candidate = {
                "material_family": it["family"],
                "title": f"[{it['item_id']}] {it['title']}",
                "myth_busted": f"현장 단일 기준 추정 반증: {it['title']}",
                "verified_insight": it["interp"],
                "cross_material_principle": p_labels,
                "evidence": [{"source_doc": it["rel_path"], "quote": q} for q in it["quotes"]],
                "scope_limit": it["limit"],
                "action_checklist": [
                    f"발주·검수 시 {it['item_id']} 기준 핵심 조건(제품코드·등급·환경)을 분리 기록",
                    "원문 적용 한계와 국내 취급 SKU 시험성적서·시공상세 일치 여부를 출고 전 교차 확인",
                ],
                "valid_from": "2026-09-22",
            }
            stm_id = f"stm-{it['item_id'].lower()}"
            base_ltm_id = f"ltm-{it['item_id'].lower()}"
            cand_hash = compute_candidate_content_hash(candidate)
            prior_ltm = memory.get_latest_ltm_for_base_id(base_ltm_id)
            stm_meta = memory.ingest_to_stm(
                stm_id=stm_id,
                session_id="auto-miner-2026-12-18",
                material_family=it["family"],
                hypothesis_title=candidate["title"],
                claim_text=candidate["verified_insight"],
                evidence_items=candidate["evidence"],
                scope_limit=candidate["scope_limit"],
                created_at=as_of,
                content_hash=cand_hash,
            )
            changed_since_prior = stm_meta["content_changed"] or bool(
                prior_ltm and prior_ltm.get("content_hash") and prior_ltm["content_hash"] != cand_hash
            )

            res = orchestrator.run_candidate(run_id=f"run-{it['item_id'].lower()}", candidate=candidate)
            if res.semantic_audit:
                support_ratios.append(res.semantic_audit.get("support_ratio", 0.0))
                novelty_scores.append(res.semantic_audit.get("novelty_score", 0.0))

            if res.state.status == "awaiting_human":
                seen_published.append(f"{candidate['title']} {candidate['verified_insight']}")
                scores_by_family.setdefault(it["family"], []).append(res.eval_score)

                if it["item_id"] in parsed_decisions:
                    decision, expected_hash = parsed_decisions[it["item_id"]]
                    if decision and expected_hash is None and changed_since_prior:
                        reason = (
                            "approval invalidated: content changed since prior review/LTM; "
                            "explicit content_hash-bound re-approval required"
                        )
                        memory.reject_stm(stm_id, reason)
                        held_items.append({"item_id": it["item_id"], "reasons": [reason]})
                        continue

                    res = orchestrator.resume_human_decision(
                        res,
                        approved=decision,
                        reviewer_note="explicit human review decision",
                        expected_content_hash=expected_hash,
                    )
                    if decision and orchestrator.assert_approval_valid(res):
                        memory.promote_to_ltm(
                            stm_id=stm_id,
                            ltm_id=base_ltm_id,
                            material_family=it["family"],
                            title=candidate["title"],
                            myth_busted=candidate["myth_busted"],
                            verified_insight=candidate["verified_insight"],
                            cross_material_principle=candidate["cross_material_principle"],
                            evidence_items=candidate["evidence"],
                            scope_limit=candidate["scope_limit"],
                            action_checklist=candidate["action_checklist"],
                            score_total=res.eval_score,
                            score_breakdown=res.eval_breakdown,
                            promoted_at=as_of,
                            valid_from="2026-09-22",
                            approved_content_hash=res.approved_content_hash,
                        )
                    else:
                        memory.reject_stm(stm_id, "; ".join(res.state.hold_reasons))
                        held_items.append({"item_id": it["item_id"], "reasons": res.state.hold_reasons})
                else:
                    awaiting_human_items.append(
                        {
                            "item_id": it["item_id"],
                            "family": it["family"],
                            "score": res.eval_score,
                            "support_ratio": res.semantic_audit.get("support_ratio", 0.0),
                            "content_hash": res.reviewed_content_hash,
                        }
                    )
            else:
                memory.reject_stm(stm_id, "; ".join(res.state.hold_reasons))
                held_items.append({"item_id": it["item_id"], "reasons": res.state.hold_reasons})

        active_ltm = memory.list_active_ltm(as_of=as_of)
        all_passed_scores = [s for scs in scores_by_family.values() for s in scs]
        family_scores = {
            fam: {
                "count": len(scores),
                "avg_score": round(sum(scores) / len(scores), 1),
            }
            for fam, scores in sorted(scores_by_family.items())
        }
        overall_avg = round(
            sum(all_passed_scores) / len(all_passed_scores), 1
        ) if all_passed_scores else 0.0
        avg_support = round(sum(support_ratios) / len(support_ratios), 3) if support_ratios else 0.0
        avg_novelty = round(sum(novelty_scores) / len(novelty_scores), 3) if novelty_scores else 0.0
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        return {
            "corpus_source": corpus_source,
            "elapsed_ms": elapsed_ms,
            "corpus_files": len(entries),
            "material_families_count": len({e["family"] for e in entries}),
            "mined_items_total": len(all_items),
            "awaiting_human_count": len(awaiting_human_items),
            "promoted_ltm_count": len(active_ltm),
            "held_count": len(held_items),
            "unassigned_principle_count": unassigned_principle_count,
            "overall_avg_score": overall_avg,
            "avg_semantic_support_ratio": avg_support,
            "avg_novelty_score": avg_novelty,
            "family_breakdown": family_scores,
            "held_samples": held_items[:10],
            "cross_material_principles": [
                {
                    "principle_id": p["principle_id"],
                    "principle_label": p["principle_label"],
                    "cross_material_count": p["cross_material_count"],
                    "material_families": p["material_families"],
                }
                for p in mined_principles
            ],
            "graph_stats": graph.stats(),
            "memory_stats": memory.stats(),
        }
    finally:
        graph.close()
        memory.close()


if __name__ == "__main__":
    out = run_autonomous_9family_engine()
    print(json.dumps(out, ensure_ascii=False, indent=2))
