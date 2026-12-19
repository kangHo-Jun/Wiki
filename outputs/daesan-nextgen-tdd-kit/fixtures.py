"""100% synthetic building-materials fixtures for isolated TDD verification.

Contains NO real customer names, phone numbers, credentials, or private `w*`
production text. All documents model realistic Daesan domain scenarios
(doors, MDF, hardware, pocket doors, windows).
"""

SYNTHETIC_DOCS = [
    # 1. Duplicate stem in different folders (P1)
    {
        "rel_path": "wiki/doors/spec.md",
        "title": "포켓도어 레일 점검 규격",
        "page_type": "concept",
        "source_scope": "public",
        "material": "포켓도어",
        "valid_from": "2025-01-01",
        "valid_to": None,
        "updated_at": "2026-06-01",
        "supersedes": None,
        "mtime_ns": 1_700_000_000_000_000_000,
        "body": "포켓도어 레일 고장 시 벽체 앞 붙박이장이 있으면 상부 점검구 접근이 막혀 마감 철거비가 발생한다.",
    },
    {
        "rel_path": "wiki/mdf/spec.md",
        "title": "MDF 욕실 문틀 수분 규격",
        "page_type": "concept",
        "source_scope": "public",
        "material": "MDF",
        "valid_from": "2025-01-01",
        "valid_to": None,
        "updated_at": "2026-06-01",
        "supersedes": None,
        "mtime_ns": 1_700_000_000_000_000_000,
        "body": "MDF 문틀은 필름을 붙여도 하부 절단면과 경첩 타공부로 습기가 스며들면 팽창 하자가 발생한다.",
    },
    # 2. Bi-temporal price change (old vs new, with intentionally misleading mtime!)
    {
        "rel_path": "wiki/prices/abs-door-2024.md",
        "title": "ABS 도어 기본 단가표 (2024)",
        "page_type": "source",
        "source_scope": "public",
        "material": "ABS도어",
        "valid_from": "2024-01-01",
        "valid_to": "2025-12-31",
        "updated_at": "2026-12-01",  # Recently edited typo fix — MUST NOT beat valid_to!
        "supersedes": None,
        "mtime_ns": 1_800_000_000_000_000_000,  # Newer mtime than 2026 doc on purpose
        "body": "2024년 ABS 도어 기본 세트 기준 단가는 120,000원이며 문틀 폭 110mm 기준이다.",
    },
    {
        "rel_path": "wiki/prices/abs-door-2026.md",
        "title": "ABS 도어 기본 단가표 (2026)",
        "page_type": "source",
        "source_scope": "public",
        "material": "ABS도어",
        "valid_from": "2026-01-01",
        "valid_to": None,
        "updated_at": "2026-01-05",
        "supersedes": "wiki/prices/abs-door-2024.md",
        "mtime_ns": 1_767_571_200_000_000_000,  # Older mtime than 2024 typo-fixed file
        "body": "2026년 ABS 도어 기본 세트 기준 단가는 145,000원으로 인상되었으며 125mm 문틀은 별도 추가된다.",
    },
    # 3. Public myth vs manufacturer spec / anonymized field pattern (Contradiction)
    {
        "rel_path": "wiki/external/blog-mdf-myth.md",
        "title": "블로그 일반론: 인테리어 필름 방수",
        "page_type": "source",
        "source_scope": "public",
        "material": "MDF",
        "valid_from": "2024-03-01",
        "valid_to": None,
        "updated_at": "2024-03-01",
        "supersedes": None,
        "mtime_ns": 1_710_000_000_000_000_000,
        "body": "욕실 문틀에 MDF를 써도 인테리어 필름을 꼼꼼히 시공하면 습기가 완전히 차단되어 안전하다.",
    },
    {
        "rel_path": "wiki/field/anon-hinge-handing.md",
        "title": "익명 현장 패턴: 플래그 경첩 좌우 오발주",
        "page_type": "entity",
        "source_scope": "anonymized_pattern",
        "material": "경첩",
        "valid_from": "2025-06-01",
        "valid_to": None,
        "updated_at": "2026-05-10",
        "supersedes": None,
        "mtime_ns": 1_778_000_000_000_000_000,
        "body": "플래그형 댐핑 경첩은 일반 이지경첩과 달리 좌우 구분이 있어 열림 방향 미확인 시 재발주 비용이 발생한다.",
    },
    {
        "rel_path": "wiki/windows/lower-finish-scope.md",
        "title": "창호 교체 하부 마감 공정 누락",
        "page_type": "concept",
        "source_scope": "anonymized_pattern",
        "material": "창호",
        "valid_from": "2025-05-01",
        "valid_to": None,
        "updated_at": "2026-04-01",
        "supersedes": None,
        "mtime_ns": 1_775_000_000_000_000_000,
        "body": "창호 교체 견적에서 창 하부 막음 목공 공정이 빠지면 마감 단계에서 추가 철거와 재시공 비용이 역전된다.",
    },
]

SYNTHETIC_EDGES = [
    # Contradiction: public myth vs MDF spec
    {
        "src_doc": "wiki/mdf/spec.md",
        "dst_doc": "wiki/external/blog-mdf-myth.md",
        "relation": "contradicts",
        "weight": 1.0,
        "principle_tag": "절단면_접점_미밀봉",
        "evidence_note": "필름 표면과 별개로 절단면·타공부 습기 침투 시 팽창 발생",
    },
    # Cross-material shared failure principle: pocket door + MDF + window
    {
        "src_doc": "wiki/doors/spec.md",
        "dst_doc": "wiki/windows/lower-finish-scope.md",
        "relation": "cost_reverses",
        "weight": 0.9,
        "principle_tag": "선행공정_미확정_철거비역전",
        "evidence_note": "선행 공정·점검구 미확보 시 부분 수리보다 주변 마감 철거비가 커짐",
    },
    {
        "src_doc": "wiki/field/anon-hinge-handing.md",
        "dst_doc": "wiki/doors/spec.md",
        "relation": "requires_before",
        "weight": 0.85,
        "principle_tag": "발주전_사양확정",
        "evidence_note": "도어 발주 전 경첩 좌우 구분과 가공 위치 확정 필수",
    },
    # Temporal supersedes edge
    {
        "src_doc": "wiki/prices/abs-door-2026.md",
        "dst_doc": "wiki/prices/abs-door-2024.md",
        "relation": "supersedes",
        "weight": 1.0,
        "principle_tag": "단가_규격_갱신",
        "evidence_note": "2026년 단가표가 2024년 단가표를 대체",
    },
]

SYNTHETIC_ORDER_ANOMALIES = [
    {
        "material": "경첩",
        "issue_code": "HANDING_REORDER",
        "occurrence_count": 14,
        "avg_rework_cost_krw": 180000,
        "linked_doc": "wiki/field/anon-hinge-handing.md",
    },
    {
        "material": "투습방수지",  # Out-of-scope item to test owner feedback suppression
        "issue_code": "UV_EXPOSURE",
        "occurrence_count": 5,
        "avg_rework_cost_krw": 90000,
        "linked_doc": "wiki/external/blog-mdf-myth.md",
    },
]

SYNTHETIC_PRIVATE_HITS = {
    "w_synthetic_001": {
        "title": "합성 비공개 메모",
        "span": (
            "앞부분일반텍스트가들어가고중간에민감한현장고유표현시크릿토큰알파가있으며"
            "끝부분에는또다른비공개식별문구오메가테스트가존재한다"
        ),
    }
}
