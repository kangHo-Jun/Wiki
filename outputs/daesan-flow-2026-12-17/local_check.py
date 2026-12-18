"""Pure-local duplicate and privacy checks for private/reserved/draft corpus items.

No text from private (`w*`) items may leave this module to an external model.
Search scores and matched decision axes are signals for holding/review, never
factual evidence that two claims are identical in real-world outcome.
"""
import re

DECISION_AXES = {
    '절단면 견적': ['절단면|모서리|재단면', '둘레|길이', '견적|비용|경제성|마감비'],
    '정비 접근': ['가구|붙박이장', '문짝|도어|댐퍼', '수리|탈착|빼내|점검'],
    '조달 위험': [
        '원공장|같은공장|생산처|생산라인|단일제조원',
        '조달|거래처|납품업체|공급처|매입창구|구매선',
        '중단|분산|공급위험|물량이끊|조달차질',
    ],
    '교체판 초기 선별': [
        '예비판|보수용판|교체용판|남겨둔판|여유판',
        '배치|옆에서|색차|나란히|색맞춤|색을맞',
        '교체|보수|수선',
    ],
    '부재별 수종': ['오동나무', '수종', '부재|혼합|혼용'],
    '매립 선행': [
        '보강|매립',
        '장착|설치|기반',
        '제작전|마감전|도장전|마감을먼저',
        '선정|미리|먼저|앞당',
    ],
    '사양 대응': [
        '위치별|공간별|방별|부재별',
        '누락|뒤바|전도|뒤집|빠지',
        '대조|주문표|발주표',
    ],
    '노출과 작동': ['노출|가려|보이', '가공|배치', '작동|닫힐|이동거리|개폐'],
}

PII_PATTERN = re.compile(
    r'https?://\S+|\S+@\S+|\b\d{2,4}[- .]\d{3,4}[- .]\d{4}\b|\d{4}-\d{4}|[a-zA-Z0-9_-]{26,}'
)


def norm(text):
    return re.sub(r'[^가-힣a-z0-9]', '', (text or '').lower())


def trigrams(text):
    s = norm(text)
    if len(s) < 3:
        return set()
    return {s[i:i + 3] for i in range(len(s) - 2)}


def match_axes(text):
    n = norm(text)
    return sorted(
        axis for axis, patterns in DECISION_AXES.items()
        if all(re.search(p, n) for p in patterns)
    )


def default_scrub(text):
    return PII_PATTERN.sub(' ', text or '')


def check_local_duplicates(candidate, hits, local_corpus=None, cosine_threshold=0.18, trigram_threshold=0.78):
    """Return structured local hold signals from `w*` hits and optional full local corpus.

    Each entry is a dict with keys: `id`, `signals`, `cosine`, `trigram_overlap`, `axes`.
    This function runs strictly locally and never forwards private text externally.
    """
    act_text = ' '.join(str(candidate.get(k, '')) for k in ('act', 'idea') if candidate.get(k))
    query_text = ' '.join(str(candidate.get(k, '')) for k in ('fact', 'hyp', 'act', 'idea') if candidate.get(k))
    q_norm = norm(act_text)
    q_grams = trigrams(act_text)
    q_axes = set(match_axes(query_text))

    findings = {}

    def record(key, signal, cosine=None, trigram=None, axes=None):
        entry = findings.setdefault(key, {
            'id': key,
            'signals': [],
            'cosine': None,
            'trigram_overlap': None,
            'axes': [],
        })
        if signal not in entry['signals']:
            entry['signals'].append(signal)
        if cosine is not None:
            entry['cosine'] = round(float(cosine), 5)
        if trigram is not None:
            entry['trigram_overlap'] = round(float(trigram), 5)
        if axes:
            entry['axes'] = sorted(set(entry['axes']) | set(axes))

    # 1. Check bigram cosine hits from rank() (private `w*` keys only)
    for k, v in (hits or {}).items():
        if not k.startswith('w'):
            continue
        score = float(v.get('score', 0.0))
        if score >= cosine_threshold:
            record(k, 'cosine_threshold', cosine=score)
        text = f"{v.get('title', '')} {v.get('span', '')}"
        t_norm = norm(text)
        t_grams = trigrams(text)
        overlap = (len(q_grams & t_grams) / max(1, len(q_grams))) if q_grams else 0.0
        if q_grams and overlap >= trigram_threshold:
            record(k, 'trigram_overlap', trigram=overlap)
        if q_norm and len(q_norm) >= 12 and q_norm in t_norm:
            record(k, 'substring_match', trigram=1.0)
        shared = sorted(q_axes & set(match_axes(text)))
        if shared:
            record(k, 'decision_axis_match', axes=shared)

    # 2. Optional full local private corpus scan (e.g. reserved/draft beyond top-2)
    for item in (local_corpus or []):
        key = item['id']
        text = item.get('text', '')
        t_norm = norm(text)
        t_grams = trigrams(text)
        overlap = (len(q_grams & t_grams) / max(1, len(q_grams))) if q_grams else 0.0
        if q_grams and overlap >= trigram_threshold:
            record(key, 'trigram_overlap', trigram=overlap)
        if q_norm and len(q_norm) >= 12 and q_norm in t_norm:
            record(key, 'substring_match', trigram=1.0)
        shared = sorted(q_axes & set(match_axes(text)))
        if shared:
            record(key, 'decision_axis_match', axes=shared)

    return [findings[k] for k in sorted(findings)]


def assert_no_private_leak(prompt_text, hits):
    """Raise ValueError if a distinctive span from any private `w*` hit leaked into prompt."""
    p_norm = norm(prompt_text)
    for k, v in (hits or {}).items():
        if not k.startswith('w'):
            continue
        span = norm(v.get('span', ''))
        if len(span) >= 24:
            probe = span[:24]
            if probe in p_norm:
                raise ValueError(f'private text leak detected from {k}')
