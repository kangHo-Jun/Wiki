"""Strict Semantic Claim-to-Quote Support & Novelty Verifier (Eliminates the '100-Point Trap').

Verifies that verbatim quotes do not merely exist in the source document,
but ACTUALLY support the claim semantically, numerically, and causally:
  1. Verbatim Existence: Every quote must exist verbatim in its source_doc.
  2. Numeric & Unit Grounding: Every concrete number/percentage/unit in the claim
     (e.g. '83%', '120일', '100mm', '7일') MUST appear in the cited verbatim quotes.
  3. Directional Claim->Quote Lexical/Concept Support: Core domain nouns & predicates
     in the claim must have genuine overlap with the cited quotes (blocks unrelated quotes
     like 'plywood color is brown' -> 'reduces electricity bill by 83%').
  4. Causal / Performance Overclaim Check: If the claim asserts a specific domain effect
     (e.g. 전기료/절감/방수/불연/단열/하중/강도/결로/곰팡이/균열), that concept MUST be
     grounded in the cited quotes (or explicitly negated/scoped in the quote).
  5. Existing Content Novelty Check: Measures n-gram / Jaccard similarity against existing
     published articles/LTM cards and flags low-novelty duplicates.
"""
from __future__ import annotations

import re
import sqlite3
from typing import Any, Optional

STOPWORDS = frozenset({
    "해당", "제품", "경우", "기준", "조건", "확인", "필요", "설명", "안내", "명시",
    "구분", "적용", "사용", "현장", "시공", "발주", "자재", "문서", "자료", "원문",
    "통념", "반증", "원리", "한계", "별도", "함께", "단순", "일반", "모든", "실제",
    "가능", "여부", "상태", "방법", "결과", "원인", "주의", "참고", "비교", "대비",
    "이상", "이하", "대신", "때문", "통해", "위해", "대한", "관한", "따른", "있음",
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
]

KOREAN_PARTICLE_SUFFIXES = (
    "에서는", "에서도", "에서의", "으로는", "으로도", "부터는", "까지는",
    "에서", "으로", "까지", "부터", "보다", "처럼", "하고", "이며", "이나",
    "은", "는", "이", "가", "을", "를", "의", "에", "로", "와", "과", "도", "만",
)

# Match standalone quantitative numbers/units, excluding alphanumeric model/standard codes like WB2660, GA-231-2025, FD50, G-E01
NUMBER_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9-])\d+(?:[.,]\d+)?\s*(?:%|℃|°C|mm|cm|m|kg|g|시간|일|개월|년|원|배|회|쪽|W/m·K)?(?![A-Za-z0-9-])", re.I)
RAW_TOKEN_RE = re.compile(r"[가-힣]{2,}|[a-zA-Z0-9][a-zA-Z0-9._/-]{1,}")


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


def extract_numeric_claims(text: str) -> set[str]:
    nums: set[str] = set()
    for m in NUMBER_TOKEN_RE.findall(text or ""):
        cleaned = re.sub(r"\s+", "", m.lower())
        if re.match(r"^(19|20)\d{2}$", cleaned):
            continue
        if re.match(r"^0\d$", cleaned):
            continue
        if cleaned:
            nums.add(cleaned)
    return nums


def _active_domain_groups(text: str) -> set[str]:
    lower = (text or "").lower()
    active: set[str] = set()
    for group_name, kws in DOMAIN_EFFECT_GROUPS:
        if any(kw in lower for kw in kws):
            active.add(group_name)
    return active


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

    # 1. Numeric/unit grounding check
    claim_nums = extract_numeric_claims(claim_text)
    quote_nums = extract_numeric_claims(combined_quotes)
    ungrounded_nums: list[str] = []
    for num in sorted(claim_nums):
        digits_only = re.match(r"\d+(?:[.,]\d+)?", num)
        base = digits_only.group(0) if digits_only else num
        if num not in quote_nums and base not in combined_quotes:
            ungrounded_nums.append(num)
    if ungrounded_nums:
        fail_reasons.append(f"ungrounded numeric claim(s) not in quotes: {', '.join(ungrounded_nums)}")

    # 2. Domain/effect alignment check
    claim_domains = _active_domain_groups(claim_text)
    quote_domains = _active_domain_groups(combined_quotes)
    unsupported_domains = sorted(claim_domains - quote_domains)
    critical_unsupported = [
        d for d in unsupported_domains
        if d in {"전기·에너지", "화재·난연", "단열·열성능", "수치·비용절감"}
    ]
    if critical_unsupported:
        fail_reasons.append(
            f"claim asserts unsupported domain/effect not present in quotes: {', '.join(critical_unsupported)}"
        )
    if claim_domains and quote_domains and not (claim_domains & quote_domains):
        fail_reasons.append(
            f"semantic mismatch: claim domains {sorted(claim_domains)} vs quote domains {sorted(quote_domains)}"
        )

    # 3. Directional token support ratio
    claim_tokens = extract_content_tokens(claim_text)
    quote_tokens = extract_content_tokens(combined_quotes)
    overlap_tokens = claim_tokens & quote_tokens
    support_ratio = round(len(overlap_tokens) / len(claim_tokens), 3) if claim_tokens else 0.0
    if len(verified_quotes) > 0 and support_ratio < 0.22:
        fail_reasons.append(
            f"insufficient claim-to-quote semantic overlap ({support_ratio:.2f} < 0.22)"
        )

    # 4. Novelty / differentiation check against existing published corpus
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
