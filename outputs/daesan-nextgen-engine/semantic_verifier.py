"""Strict Semantic Claim-to-Quote Support & Novelty Verifier (P0 Hardened).

Verifies that verbatim quotes do not merely exist in the source document,
but ACTUALLY support the claim semantically, numerically, directionally, and in polarity:
  1. Verbatim Existence: Every quote must exist verbatim in its source_doc.
  2. Exact Numeric & Unit Grounding: Every concrete number+unit in the claim
     (e.g. '83%', '9.5cm', '83mm', '120일') MUST match an exact token in the cited
     verbatim quotes (blocks digit-substring smuggling like 83mm vs 183mm and
     unit-swapping like 9.5cm vs 9.5mm).
  3. Comparator / Bound Direction Polarity: Blocks lower-bound vs upper-bound
     reversals (e.g. '12mm 이상' vs '12mm 이하', '최소' vs '최대').
  4. Negation Polarity Reversal: Blocks affirming a predicate/clause that the cited
     quote explicitly negates (e.g. '방수 성능을 보장하지 않는다' -> '방수 성능을 보장한다').
  5. Independent Inference Evaluation: Strips verbatim-quoted substrings if concatenated
     into the claim so tacked-on unrelated inferences are audited independently.
  6. Domain/Effect Alignment & Directional Token Support Ratio.
  7. Existing Content Novelty / Duplicate Gate.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from typing import Any, Optional

STOPWORDS = frozenset({
    "해당", "제품", "경우", "기준", "조건", "확인", "필요", "설명", "안내", "명시",
    "구분", "적용", "사용", "현장", "시공", "발주", "자재", "문서", "자료", "원문",
    "통념", "반증", "원리", "한계", "별도", "함께", "단순", "일반", "모든", "실제",
    "가능", "여부", "상태", "방법", "결과", "원인", "주의", "참고", "비교", "대비",
    "대신", "때문", "통해", "위해", "대한", "관한", "따른", "있음", "바탕", "이를",
    "없음", "한다", "된다", "있다", "없다", "아니다", "않는다", "해야", "하면", "이다",
    "것이다", "수있다", "그리고", "하지만", "그러나", "또는", "및", "등",
})

DOMAIN_EFFECT_GROUPS: list[tuple[str, tuple[str, ...]]] = [
    ("전기·에너지", ("전기료", "전기세", "전력", "에너지", "냉난방비", "난방비")),
    ("방수·수분", ("방수", "내수", "습윤", "침수", "물노출", "수손상", "수분", "함수율", "흡습", "결로", "곰팡이", "배수", "투습")),
    ("화재·난연", ("불연", "준불연", "난연", "화재", "자기소화", "내화")),
    ("단열·열성능", ("열전도", "열관류", "단열", "보온")),
    ("경화·건조시간", ("경화", "건조", "표면막", "절단", "재도장", "가사시간", "오픈타임", "재하", "속건", "경도")),
    ("하중·강도·구조", ("하중", "정격하중", "중량", "강도", "처짐", "내력", "앵커", "경첩", "레일", "호차")),
    ("치수·변형·균열", ("팽창", "수축", "뒤틀림", "휨", "균열", "갈라짐", "두께", "겹침", "폭", "높이")),
    ("도장·접착·보수", ("도장", "프라이머", "스테인", "오일", "접착", "실리콘", "코킹", "플래싱", "절단면", "방부")),
    ("색상·외관", ("색상", "녹색", "무착색", "착색", "갈색", "표면")),
    ("수치·비용절감", ("절감", "줄어든다", "감소", "향상", "증가")),
    ("물류·운송", ("운송", "항구", "선적", "수입항", "배송")),
]

KOREAN_PARTICLE_SUFFIXES = (
    "에서는", "에서도", "에서의", "으로는", "으로도", "부터는", "까지는",
    "에서", "으로", "까지", "부터", "보다", "처럼", "하고", "이며", "이나",
    "하지", "한다", "된다", "이다",
    "은", "는", "이", "가", "을", "를", "의", "에", "로", "와", "과", "도", "만",
)

# Standalone quantitative number + optional unit, excluding alphanumeric model/standard codes
NUMBER_UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9.\-])(\d+(?:[.,]\d+)?)\s*(%|℃|°C|mm|cm|m|kg|g|시간|일|개월|년|원|배|회|쪽|W/m·K)?(?![A-Za-z0-9.\-])",
    re.I,
)
RAW_TOKEN_RE = re.compile(r"[가-힣]{2,}|[a-zA-Z0-9][a-zA-Z0-9._/-]{1,}")

LOWER_BOUND_RE = re.compile(
    r"(이상|초과|최소|넘어야|보다\s*크|보다\s*큰|보다\s*높|보다\s*긴|보다\s*넓|보다\s*두꺼|>=|≥)"
)
UPPER_BOUND_RE = re.compile(
    r"(이하|미만|최대|이내|넘지|보다\s*작|보다\s*낮|보다\s*짧|보다\s*좁|보다\s*얇|<=|≤)"
)

NEGATION_RE = re.compile(
    r"(지\s*않|지\s*못|않는다|않음|않아|않는|안\s*된|안\s*됨|안\s*한다|못한다|못함|"
    r"불가|부적합|금지|제외|아니다|아니라|아니며|아니라고|없다|없음|없는|"
    r"미보장|미충족|미확인|비권장|어렵다|할\s*수\s*없|수\s*없다|"
    r"\bnot\b|\bcannot\b|\bnever\b|\bunsuitable\b|\bprohibited\b)",
    re.I,
)

CLAUSE_SPLIT_RE = re.compile(r"(?<=[.!?다])\s+|\n+|;\s*")


def compute_candidate_content_hash(candidate: dict[str, Any]) -> str:
    """Canonical SHA-256 hash of a candidate's substantive fields for approval integrity."""
    canonical = {
        "material_family": (candidate.get("material_family") or "").strip(),
        "title": (candidate.get("title") or "").strip(),
        "myth_busted": (candidate.get("myth_busted") or "").strip(),
        "verified_insight": (candidate.get("verified_insight") or "").strip(),
        "cross_material_principle": (candidate.get("cross_material_principle") or "").strip(),
        "evidence": [
            {
                "source_doc": (e.get("source_doc") or "").strip(),
                "quote": (e.get("quote") or "").strip(),
            }
            for e in (candidate.get("evidence") or [])
            if isinstance(e, dict)
        ],
        "scope_limit": (candidate.get("scope_limit") or "").strip(),
        "action_checklist": [
            c.strip() for c in (candidate.get("action_checklist") or []) if isinstance(c, str)
        ],
        "valid_from": (candidate.get("valid_from") or "").strip(),
        "valid_to": (candidate.get("valid_to") or "").strip(),
    }
    blob = json.dumps(canonical, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _strip_particle(tok: str) -> str:
    for suf in KOREAN_PARTICLE_SUFFIXES:
        if tok.endswith(suf) and len(tok) - len(suf) >= 2:
            return tok[: -len(suf)]
    return tok


def extract_content_tokens(text: str) -> set[str]:
    tokens: set[str] = set()
    for m in RAW_TOKEN_RE.findall(text or ""):
        t = m.lower()
        if re.match(r"^[가-힣]+$", t):
            stem = _strip_particle(t)
            if len(stem) >= 2 and stem not in STOPWORDS:
                tokens.add(stem)
                if len(stem) >= 4:
                    for i in range(0, len(stem) - 1):
                        bg = stem[i : i + 2]
                        if bg not in STOPWORDS:
                            tokens.add(bg)
        else:
            if len(t) >= 2 and t not in STOPWORDS:
                tokens.add(t)
    return tokens


def _norm_unit(u: Optional[str]) -> str:
    if not u:
        return ""
    u_clean = u.strip()
    if u_clean.lower() in {"°c", "℃"}:
        return "℃"
    return u_clean.lower()


def extract_numeric_unit_spans(text: str) -> list[dict[str, Any]]:
    """Extract exact (value, unit) occurrences with character offsets."""
    spans: list[dict[str, Any]] = []
    for m in NUMBER_UNIT_RE.finditer(text or ""):
        raw_val = m.group(1).replace(",", "")
        unit = _norm_unit(m.group(2))
        if not unit and re.match(r"^(19|20)\d{2}$", raw_val):
            continue
        if not unit and re.match(r"^0\d$", raw_val):
            continue
        spans.append(
            {
                "value": raw_val,
                "unit": unit,
                "token": f"{raw_val}{unit}",
                "start": m.start(),
                "end": m.end(),
            }
        )
    return spans


def extract_numeric_claims(text: str) -> set[str]:
    return {sp["token"] for sp in extract_numeric_unit_spans(text)}


def _active_domain_groups(text: str) -> set[str]:
    lower = (text or "").lower()
    active: set[str] = set()
    for group_name, kws in DOMAIN_EFFECT_GROUPS:
        if any(kw in lower for kw in kws):
            active.add(group_name)
    return active


def _check_comparator_direction(
    claim_text: str,
    combined_quotes: str,
    claim_spans: list[dict[str, Any]],
    quote_spans: list[dict[str, Any]],
) -> list[str]:
    """Block bound-direction reversals like '12mm 이상' vs '12mm 이하'."""
    errors: list[str] = []
    # 1. Per-quantity local window check
    for csp in claim_spans:
        c_ctx = claim_text[max(0, csp["start"] - 16) : min(len(claim_text), csp["end"] + 16)]
        c_low = bool(LOWER_BOUND_RE.search(c_ctx))
        c_high = bool(UPPER_BOUND_RE.search(c_ctx))
        if not (c_low ^ c_high):
            continue
        matching_q = [
            qsp for qsp in quote_spans
            if qsp["value"] == csp["value"] and (not csp["unit"] or qsp["unit"] == csp["unit"])
        ]
        if not matching_q:
            continue
        q_low_any = False
        q_high_any = False
        for qsp in matching_q:
            q_ctx = combined_quotes[max(0, qsp["start"] - 16) : min(len(combined_quotes), qsp["end"] + 16)]
            if LOWER_BOUND_RE.search(q_ctx):
                q_low_any = True
            if UPPER_BOUND_RE.search(q_ctx):
                q_high_any = True
        if c_low and q_high_any and not q_low_any:
            errors.append(
                f"comparator direction mismatch on {csp['token']}: claim asserts lower-bound (이상/최소) vs quote upper-bound (이하/최대)"
            )
        elif c_high and q_low_any and not q_high_any:
            errors.append(
                f"comparator direction mismatch on {csp['token']}: claim asserts upper-bound (이하/최대) vs quote lower-bound (이상/최소)"
            )

    # 2. Global fallback when both sides use pure opposite bounds
    if not errors:
        c_low_g = bool(LOWER_BOUND_RE.search(claim_text))
        c_high_g = bool(UPPER_BOUND_RE.search(claim_text))
        q_low_g = bool(LOWER_BOUND_RE.search(combined_quotes))
        q_high_g = bool(UPPER_BOUND_RE.search(combined_quotes))
        if (c_low_g and not c_high_g) and (q_high_g and not q_low_g):
            errors.append("comparator direction mismatch: claim asserts lower-bound vs quote upper-bound")
        elif (c_high_g and not c_low_g) and (q_low_g and not q_high_g):
            errors.append("comparator direction mismatch: claim asserts upper-bound vs quote lower-bound")
    return errors


def _check_negation_polarity(claim_text: str, combined_quotes: str) -> list[str]:
    """Block affirming a clause/predicate that the cited quote explicitly negates."""
    errors: list[str] = []
    q_clauses = [c.strip() for c in CLAUSE_SPLIT_RE.split(combined_quotes) if len(c.strip()) >= 6]
    c_clauses = [c.strip() for c in CLAUSE_SPLIT_RE.split(claim_text) if len(c.strip()) >= 6]

    for qc in q_clauses:
        if not NEGATION_RE.search(qc):
            continue
        q_toks = extract_content_tokens(qc)
        if not q_toks:
            continue
        for cc in c_clauses:
            if NEGATION_RE.search(cc):
                continue  # Claim also preserves negation
            c_toks = extract_content_tokens(cc)
            if not c_toks:
                continue
            shared = q_toks & c_toks
            overlap_c = len(shared) / len(c_toks)
            if len(shared) >= 2 and overlap_c >= 0.45:
                errors.append(
                    f"negation polarity reversal: quote negates '{qc[:45]}' while claim affirms '{cc[:45]}'"
                )
                return errors
    return errors


def _strip_embedded_quotes(claim_text: str, verified_quotes: list[str]) -> str:
    """Remove verbatim quote substrings from claim_text to isolate independent inference."""
    residual = claim_text
    for q in sorted(verified_quotes, key=len, reverse=True):
        q_clean = q.strip().rstrip(".")
        if len(q_clean) >= 10:
            residual = residual.replace(q.strip(), " ")
            residual = residual.replace(q_clean, " ")
    residual = re.sub(r"이를\s*바탕으로|이에\s*따라|따라서", " ", residual)
    residual = re.sub(r"\s+", " ", residual).strip(" .,:;-")
    return residual


def compute_novelty_score(
    claim_text: str,
    existing_texts: list[str],
    duplicate_threshold: float = 0.72,
) -> dict[str, Any]:
    """Compare claim against existing published/LTM texts using token Jaccard similarity."""
    if not existing_texts:
        return {"novelty_score": 1.0, "max_similarity": 0.0, "is_duplicate": False}
    claim_toks = extract_content_tokens(claim_text)
    if not claim_toks:
        return {"novelty_score": 0.0, "max_similarity": 1.0, "is_duplicate": True}
    max_sim = 0.0
    for other in existing_texts:
        other_toks = extract_content_tokens(other)
        if not other_toks:
            continue
        inter = len(claim_toks & other_toks)
        union = len(claim_toks | other_toks)
        sim = inter / union if union else 0.0
        if sim > max_sim:
            max_sim = sim
    return {
        "novelty_score": round(1.0 - max_sim, 3),
        "max_similarity": round(max_sim, 3),
        "is_duplicate": max_sim >= duplicate_threshold,
    }


def verify_claim_quote_support(
    claim_text: str,
    evidence_items: list[dict[str, Any]],
    conn: sqlite3.Connection,
    existing_published_texts: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Verify whether cited verbatim quotes genuinely support `claim_text`."""
    fail_reasons: list[str] = []
    verified_quotes: list[str] = []

    if not evidence_items:
        fail_reasons.append("missing evidence")
    for ev in evidence_items:
        doc_path = (ev.get("source_doc") or "").strip()
        quote = (ev.get("quote") or "").strip()
        row = conn.execute("SELECT body FROM docs WHERE rel_path = ?", (doc_path,)).fetchone()
        if not row or not quote or quote not in row["body"]:
            fail_reasons.append(f"ungrounded quote in {doc_path}")
        else:
            verified_quotes.append(quote)

    combined_quotes = " ".join(verified_quotes)

    # Isolate independent inference text if verbatim quotes were prepended/concatenated
    residual_text = _strip_embedded_quotes(claim_text, verified_quotes)
    eval_text = residual_text if len(extract_content_tokens(residual_text)) >= 2 else claim_text

    # 1. Exact numeric & unit grounding check (no substring match, no unit swap)
    claim_spans = extract_numeric_unit_spans(eval_text)
    quote_spans = extract_numeric_unit_spans(combined_quotes)
    quote_exact_pairs = {(sp["value"], sp["unit"]) for sp in quote_spans}
    quote_values = {sp["value"] for sp in quote_spans}

    ungrounded_nums: list[str] = []
    for sp in claim_spans:
        if sp["unit"]:
            if (sp["value"], sp["unit"]) not in quote_exact_pairs:
                ungrounded_nums.append(sp["token"])
        else:
            if sp["value"] not in quote_values:
                ungrounded_nums.append(sp["token"])
    ungrounded_nums = sorted(set(ungrounded_nums))
    if ungrounded_nums:
        fail_reasons.append(
            f"ungrounded numeric/unit claim(s) not in quotes: {', '.join(ungrounded_nums)}"
        )

    # 2. Comparator / bound direction polarity check (이상 vs 이하, 최소 vs 최대)
    if verified_quotes:
        fail_reasons.extend(
            _check_comparator_direction(eval_text, combined_quotes, claim_spans, quote_spans)
        )

    # 3. Negation polarity reversal check (보장하지 않는다 -> 보장한다)
    if verified_quotes:
        fail_reasons.extend(_check_negation_polarity(eval_text, combined_quotes))

    # 4. Domain/effect alignment check
    claim_domains = _active_domain_groups(eval_text)
    quote_domains = _active_domain_groups(combined_quotes)
    unsupported_domains = sorted(claim_domains - quote_domains)
    critical_unsupported = [
        d for d in unsupported_domains
        if d in {"전기·에너지", "화재·난연", "단열·열성능", "수치·비용절감", "물류·운송"}
    ]
    if critical_unsupported:
        fail_reasons.append(
            f"claim asserts unsupported domain/effect not present in quotes: {', '.join(critical_unsupported)}"
        )
    if claim_domains and quote_domains and not (claim_domains & quote_domains):
        fail_reasons.append(
            f"semantic mismatch: claim domains {sorted(claim_domains)} vs quote domains {sorted(quote_domains)}"
        )

    # 5. Directional token support ratio (evaluated on isolated inference text)
    claim_tokens = extract_content_tokens(eval_text)
    quote_tokens = extract_content_tokens(combined_quotes)
    overlap_tokens = claim_tokens & quote_tokens
    support_ratio = round(len(overlap_tokens) / len(claim_tokens), 3) if claim_tokens else 0.0
    if len(verified_quotes) > 0:
        if support_ratio < 0.25 or (len(claim_tokens) >= 4 and len(overlap_tokens) < 2):
            fail_reasons.append(
                f"insufficient claim-to-quote semantic overlap ({support_ratio:.2f} < 0.25, shared={len(overlap_tokens)})"
            )

    # 6. Novelty / differentiation check against existing published corpus
    novelty = compute_novelty_score(claim_text, existing_published_texts or [])
    if novelty["is_duplicate"]:
        fail_reasons.append(
            f"duplicate/low-novelty vs existing published content (similarity={novelty['max_similarity']})"
        )

    return {
        "supported": len(fail_reasons) == 0,
        "verified_quote_count": len(verified_quotes),
        "support_ratio": support_ratio,
        "ungrounded_numbers": ungrounded_nums,
        "unsupported_domains": unsupported_domains,
        "novelty_score": novelty["novelty_score"],
        "max_existing_similarity": novelty["max_similarity"],
        "fail_reasons": fail_reasons,
    }
