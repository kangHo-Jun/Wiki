# LLM Wiki & 대산 2차 지식 생산 엔진 아키텍처 평가 보고서 · 2026-12-18

운영 위키(`~/LLMWiki/daesan-wiki-sync/`)는 수정하지 않고, 로컬 코드·로그·격리 SQLite 24개 DB 실측과 외부 벤치마크 자료(GraphRAG·LightRAG·HippoRAG·Zep/Graphiti·Mem0·Letta·SQLite FTS5)를 대조해 8개 영역을 평가했다.

## 검증 환경 및 도구 실행 결과

- `tsc --build`: 통과 (오류 0)
- `npx vitest run src/lib/`: 93/101 파일 통과 (`1,470 passed`, 6건 실패는 샌드박스 `127.0.0.1` 포트 바인딩 권한 제한)
- `npm run test:mocks`: 106/144 파일 통과 (`1,573 passed`, 57건 실패는 `outputs/wiki-audit-2026-11-16/` 구버전 스냅샷 테스트에 집중)
- `outputs/daesan-flow-2026-12-17/test_flow_suite.py`: 10/10 통과
- 격리 SQLite 24개 DB 프로파일링: 소규모 DB `0.01~3.85ms`, 53MB 규모 `candidate.sqlite`(3,178문서·25,158청크) 전체 스캔 `65.33ms`
- 외부 LLM CLI 교차 평가 시도: `codex`는 호스트 정책 차단(`POLICY_DECISION_DENY`), `claude`는 격리 환경 자격 증명 미연결(`Not logged in`)로 미실행

## 종합 평가표 (10점 만점)

| 영역 | 점수 | 핵심 강점 | 치명적 병목 / 한계 |
| --- | :---: | --- | --- |
| **RAG 성능** | 5.5 | Markdown 구조 인식 청킹 + 하이브리드 RRF | 한글 형태소/바이그램 미지원(2026-12-18 수정 착수), 311건 색인 누락 이력 |
| **속도** | 3.5 | SQLite 로컬 조회 수 ms 이내 | 매 검색 `WalkDir` 풀스캔, 웜 1.05~2.59초·콜드 240초 타임아웃 |
| **이차 지식 품질** | 7.5 | 행번호 근거 강제, 관찰/가설/시험 분리, Claude 반박 분리 | 동일 모델 계열 재심, 비공개 바꿔쓰기 탐지 취약, 독립 표본 미검증 |
| **스키마 구조** | 6.0 | `schema.md` 라우팅, LanceDB v2 청크 스키마, `flow.py` v2 이력 테이블 | Markdown·LanceDB·24개 SQLite 간 SSOT 부재, `page_id` 파일 스템 충돌 위험 |
| **그래프 DB** | 3.5 | `graphology` + Louvain 커뮤니티 + Adamic-Adar 가중치 | 전용 그래프 DB 없음, 주 RAG 검색 파이프라인과 단절 |
| **온톨로지** | 4.0 | 9개 평면 페이지 타입 + 도메인 용어(`CONTEXT.md`) | 무방향·무타입 `[[wikilink]]`, 계층·인과·모순 관계 부재 |
| **단기 메모리** | 4.5 | 문자 비율 기반 컨텍스트 예산(`context-budget.ts`) | 최근 10개 단순 슬라이싱, 롤링 요약·작업 메모리 부재 |
| **장기 메모리** | 5.5 | 사람 가독성 Markdown 영속성 + 사건 추적 `field.sqlite` | 이중시간성(bi-temporal)·자동 통합·모순 해소 부재 |

**종합 점수: 5.0 / 10**

## 영역별 상세 진단

1. **RAG 성능**: `text-chunker.ts`의 구조 보존 청킹과 `search.rs`의 RRF(k=60)는 견고하나, `tokenize_query`가 한자(`\u3400..\u9fff`)만 2-gram 분할하고 한글(`\uac00..\ud7af`) 조사·바이그램을 처리하지 않던 결함이 있었다(이번 작업에서 `search.rs`·`search.ts` 동시 보강). 리랭커 및 현장어 동의어 확장이 부재하다.
2. **속도**: `outputs/search-latency.log` 기준 웜 `1.05~2.59초`, 유휴 후 `240초` 타임아웃 2회 연속. 매 검색마다 최대 10,000개 `.md` 파일을 `WalkDir`로 동기 풀스캔하고 LanceDB를 매 요청 `connect()`하는 구조가 원인이다. SQLite FTS5 파생 인덱스 + 연결 풀링 도입 시 `10~50ms` 수준으로 단축 가능하다.
3. **이차 지식 품질**: 행번호 인용 강제, 과장 차단 게이트, `flow.py` v2의 실패 시 기존 후보 보존 및 감사 이력은 우수하다. 단, 동일 모델 계열 재심 편향과 미사용 동결 표본에서의 오탐/누락률은 추가 검증이 필요하다.
4. **스키마 구조**: 파일 스템 기반 `page_id`를 상대 경로/불변 ID로 전환하고, 파편화된 실험 SQLite 스키마를 통합할 필요가 있다.
5. **그래프 DB / 온톨로지**: `wiki-graph.ts`는 UI 시각화용 인메모리 무방향 그래프에 머물러 있다. SQLite 기반 타입드 엣지(`causes`, `mitigates`, `contradicts`, `supersedes`, `same_supplier_as`)와 1~2홉 검색 확장을 RRF에 통합하는 것이 현실적인 다음 단계다.
6. **단기 / 장기 메모리**: 채팅 단기 메모리는 토큰 추정 기반 롤링 요약이 필요하며, 장기 메모리는 단가·규격 변경 시 구버전을 무효화(`valid_from`/`valid_to`)하는 이중시간성 모델이 핵심 과제다.

## 우선 개선 로드맵

1. **P0**: 한글 2-gram·조사 제거 토크나이저 적용 + SQLite FTS5 파생 인덱스 및 LanceDB 연결 풀링 (`docs/audits/fts5-search-index-design-2026-12-18.md`, `scripts/fts5_search_prototype.py`)
2. **P1**: `page_id` 상대 경로/UUID화 및 이중시간성(`valid_from`, `valid_to`, `supersedes`) 메타데이터 도입
3. **P2**: SQLite 타입드 엣지 테이블 + RRF 1~2홉 그래프 검색 통합
4. **P3**: 독립 동결 표본(20~30편) 정밀도·재현율 검증 + 채팅 토큰 기반 롤링 요약
