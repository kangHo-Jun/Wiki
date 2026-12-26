# 02. 기존 개발 및 시스템 전면 감사 보고서 (2단계 포렌식 실사)

> **감사 기준 및 원칙**
> - **기준 저장소 / 리비전:** `/Users/zart/Projects/llm_wiki` · 브랜치 `wiki-ops-2026-11-20` · `HEAD = 61be6f52c12b80e9a85b07a1e23fade60bb75538` (+ 로컬 미커밋 워킹트리 포함, 수정 0건)
> - **감사 방법:** 독립 읽기 전용 서브에이전트 3개(① 코어 앱·Rust·MCP, ② `outputs/daesan-nextgen-engine`·하네스·TDD 키트, ③ `docs/audits`·`docs/content-planning`·`HANDOFF.md`)가 실제 코드와 기록을 전수 교차 대조하였다.
> - **엄격 원칙:** 기존 단위·E2E 테스트 통과(`1,552`, `17/17`, `22/22`)는 **콘텐츠 가치나 신규 지식 발굴 성능의 증거로 인정하지 않는다.** 고객명·연락처·내부 현장 원문·자격증명은 일체 배제했다.

---

## 1. 총괄 진단: 두 개로 쪼개진 시스템과 "시험 통과 착시"

현재 대산 프로젝트는 겉으로는 하나의 "차세대 AI 지식 생산 시스템"처럼 보이지만, 실제 코드를 열어보면 **완전히 단절된 두 개의 세계**로 분리되어 있다.

1. **실제 운영 앱 (`src/`, `src-tauri/`, `mcp-server/`)**:
   - 문서를 인제스트해 위키 마크다운·LanceDB 벡터·SQLite FTS5(한글 2-gram + 이중시간성)로 색인하고 데스크톱 UI와 MCP로 조회하는 **문서 보관·검색 도구**다.
   - 최근 `d03ae33`~`804d681` 커밋에서 FTS5 한글 2-gram, 연결 풀링, `rel_path` 정규화, `as_of` 필터 등 **검색 인프라 자체는 실질적으로 진전**되었다.
   - 그러나 정작 운영 경로 곳곳에 **반쪽짜리 연결**이 남아 있다(`autoIngest` 증분 임베딩과 삭제 캐스케이드의 bare stem 잔존, MCP `include_content` 본문 유실, `llm_wiki_graph` 엣지 미출력, Bi-temporal 필드의 인제스트 미생성 및 UI 미연결).
2. **격리된 차세대 지식 엔진 (`outputs/daesan-nextgen-engine/`, `outputs/daesan-nextgen-harness/`, `outputs/daesan-nextgen-tdd-kit/`)**:
   - `src/`, `src-tauri/`, `mcp-server/`, `package.json` 전체에서 참조가 **단 1건도 없는 완전 격리(0% 운영 연결) 프로토타입**이다.
   - 더 치명적인 사실은 **`daesan-nextgen-engine/` 내부에서 실제 LLM 호출이 단 한 번도 실행되지 않았다(0회)**는 점이다. `ClaudeCliProvider`·`CodexCliProvider`는 저장소 전체에서 호출부가 0곳인 데드 코드이며, 모든 E2E·하네스·벤치마크는 입력 후보를 그대로 돌려주고 고정 토큰 `420`을 찍는 `OfflineDetectiveProvider`와 규칙 채점기 `OfflineCriticProvider`(고정 토큰 `310`)로 실행됐다.
   - 하네스 기록(`runs/HISTORY.md`)에 남은 **`39.0점 → 100.0점 (+61.0점)`**과 **`multi_material_avg = 99.0`**은 실제 지식 발굴 성과가 아니라, 코드에 수동 하드코딩한 템플릿 후보를 생성기가 자동 주입한 형식 필드(최소 55~60점)와 자체 루브릭으로 자가 채점한 결과다.

### Git 상태 및 최근 커밋 흐름 요약 (`61be6f5` 기준)
- **최근 핵심 커밋 궤적:**
  - `4193a87`~`c6cecac` (2026-11-20~24): Gemini `MAX_TOKENS`·`index.md` 전체 재출력 장애 수정, 코드 기반 인덱스 병합(`index-merge.ts`), Synology `dataless` 축출 해결(로컬 이동).
  - `969df3b`~`804d681` (2026-12-17~18): 검색 계층 P0/P1 구현(한글 2-gram, SQLite FTS5 증분 동기화, LanceDB 커넥션 재사용, `rel_path` 기반 `page_id`, `as_of` 이중시간성) + `outputs/daesan-nextgen-*` 격리 엔진 구축.
  - `c7e4699` → `b757285` → `8baae0e` → `61be6f5` (2026-12-18~20): 연쇄 적대적 감사에서 적발된 P0 결함(허위 주장 100점 자동 승격, `"false"` 문자열 승인 우회, 승인 전 원문 변조, LTM 버전 충돌, 10선 실제 발행본 중복)을 땜질 패치하는 루프가 반복되다가, `61be6f5`에서 **대표가 개발 중심 루프 중단 및 사례 우선·외부 독립 검토로 방향을 전환**했다.
- **미커밋 워킹트리 관찰:** `HANDOFF.md`, `src/lib/ingest.ts`, `src/lib/ingest-queue.ts`, `src/lib/llm-client.ts`, `src/components/layout/activity-panel.tsx`, `src/components/review/review-view.tsx` 등에 미커밋 수정이 존재(예: `ingest-queue.ts`에서 `onQueueDrained -> sweepResolvedReviews` 자동 호출 제거, `blocksQueueOnResourceError` 추가)하며, `outputs/` 아래 30개 이상의 미추적 실험 폴더가 누적되어 있다.

---

## 2. 13개 핵심 서브시스템 코드 수준 정밀 감사

### 2.1 기능 구현·실행·운영 연결 4분류 총괄표

| # | 서브시스템 | 핵심 코드 위치 | ① 코드 존재 | ② 실제 실행됨 | ③ 운영 연결 | ④ 계획만/단절 | 핵심 감사 소견 |
|---|-----------|---------------|:---:|:---:|:---:|:---:|---|
| 1 | **원본 수집 & 인제스트** | `src-tauri/src/commands/file_sync.rs`, `clip_server.rs`, `src/lib/ingest.ts`, `ingest-queue.ts`, `index-merge.ts` | O | O (실 Gemini 검증) | **O** | 부분 데드패스 | `autoIngest` 운영 작동. 단, `startIngest`(`ingest.ts:2958`)·`executeIngestWrites`(`chat-panel.tsx:562`) 데드패스 잔존, 비-entity 전부 `### 기타` 평탄화 |
| 2 | **청킹 & 임베딩** | `src/lib/text-chunker.ts`, `src/lib/embedding.ts`, `wiki-page-delete.ts:76` | O | O | **부분 불일치** | **단절/누수** | `embedAllPages`(`embedding.ts:666`)는 `wiki/...` canonical ID 사용, 그러나 `ingest.ts:1319,2948`·`wiki-page-delete.ts:76`·`source-lifecycle.ts:404`는 **bare stem** 유지 → 동명 충돌·고아 벡터 잔존 |
| 3 | **벡터 DB (LanceDB) & 하이브리드 RRF** | `src-tauri/src/commands/vectorstore.rs`, `search.rs:135-254` | O | O | **O** | ANN 미구현 | 커넥션 풀링·RRF(`K=60`) 운영 연결. 단, `create_index` 0건(**전수 브루트포스 스캔**), 2026-12-15 운영 감사에서 8,141파일 중 **2,856개 `no_id`(상담 311개 전원 누락)** |
| 4 | **SQLite FTS5 & 이중시간성** | `src-tauri/src/commands/search/schema.sql`, `index.rs`, `search.rs:333-444` | O | O (합성 1만문서 38ms) | **부분 연결** | **UI·Ingest 단절** | 한글 2-gram·조사 41종·증분 sync·`as_of` 구현 우수. 그러나 `ingest.ts:2052-2073`이 `valid_from`/`valid_to`/`supersedes`를 생성 안 하고, UI(`chat-panel.tsx:235`, `search-view.tsx:53`)도 `asOf` 미전달 |
| 5 | **위키 지식 생성 스키마** | `src/lib/wiki-schema.ts:27-92`, `ingest.ts:1754-1797,2017-2159` | O | O | **O** | - | 7개 기본 프론트매터만 강제(유효기간·예외조건·적용한계 부재). 기존 폴더에 새 타입 쓰거나 기존 타입을 하위폴더에 쓰면 **페이지 전체 드롭** |
| 6 | **지식 그래프 & 관계 생성** | (운영) `src/lib/graph-relevance.ts`, `api_server.rs:1259` / (실험) `p3_graph_rag.py` | O | 운영: 무테스트 / 실험: 오프라인 | 운영: 무타입만 / 실험: **X** | 이원화·미연결 | 운영 TS 그래프는 단위테스트 0건·bare stem ID 충돌·무타입 위키링크; Rust API 그래프는 가중치 1.0 고정. `p3_graph_rag.py` 7관계 타입드 그래프는 격리 SQLite에만 존재 |
| 7 | **MCP 검색 및 조회** | `mcp-server/src/index.ts`, `api-client.ts`, `api_server.rs` | O | `api-client`만 테스트 | **O (옵트인)** | **기능 결손** | `include_content=true`를 Rust가 반환해도 `api-client.ts:276-294`와 `index.ts:287-313`이 **파싱·출력 모두 유실**. `llm_wiki_graph`(`index.ts:352-374`)는 **엣지 목록 미출력**. `POST /chat`은 HTTP 501 스텁 |
| 8 | **2차 지식 생성 엔진** | `outputs/daesan-nextgen-engine/auto_miner.py`, `p2_p5_pipeline.py`, `llm_orchestrator.py` | O | **오프라인 모의만** (실 LLM 0회) | **X (0%)** | CLI 데드코드 | `auto_miner.py`는 이미 편집된 문서(`SECTION_RE`, `## 원문에서 확인한 내용`)에서 텍스트를 복사·조립. `ClaudeCliProvider`/`CodexCliProvider` 호출부 0곳. 루프백 시 이전 비평 미전달(`llm_orchestrator.py:221-224`) |
| 9 | **현장 사건 추적 엔진** | `outputs/daesan-cases-2026-12-17/engine.py`, `schema.sql` | O | 오프라인 규칙만 | **X (0%)** | Nextgen에도 없음 | 10개 고정 증상 앵커 + 동일 상대/8시간 규칙. 311카드 → 62잠정 사건 중 **원인·조치·해결 모두 확인 0건**, 별건 구분 실패 |
| 10 | **가설 발굴 및 검증** | `outputs/daesan-nextgen-engine/semantic_verifier.py` | O | 오프라인 규칙만 | **X (0%)** | - | Verbatim·숫자/단위·부등호·단방향 부정 검사 구현. 그러나 **긍정→부정 역반전, 폭·높이 교환, A/B 모델 치환, 미만↔이하 변조** 5종 반례 전부 통과(`recheck-b757285.py`). 반대로 어휘 겹침 부족으로 45건 중 36건 과잉 보류 |
| 11 | **콘텐츠 가치 평가** | `outputs/daesan-nextgen-engine/p2_p5_pipeline.py:119-223`, `gypsum_benchmark.py` | O | 오프라인 규칙만 | **X (0%)** | 가중치 미검증 | `auto_miner.py`가 `scope_limit`(15)+고정 날짜(10)+템플릿 체크리스트(15)+제목 복사 `myth_busted`(15~20) = **최소 55~60점을 자동 주입**. `" / "` 기호 유무로 4점 가산(`p2_p5_pipeline.py:180`) |
| 12 | **중복과 과장 탐지** | `auto_miner.py:338,400`, `semantic_verifier.py:272-298`, `p2_p5_pipeline.py:43-47` | O | 오프라인 규칙만 | **X (0%)** | 발행본 미연동 | `seen_published = []` **항상 빈 배열로 시작**(발행 77편·RSS 50건·394파일·LTM 미로드), 순서 의존 Jaccard(0.72)로 바꿔쓰기 통과. 과장 탐지는 협소 정규식 3종뿐 |
| 13 | **기억(STM/LTM) 및 승인 구조** | `outputs/daesan-nextgen-engine/p4_memory.py`, `llm_orchestrator.py:291-355` | O | 오프라인 모의만 | **X (0%)** | **승인 우회 버그 잔존** | 해시 바인딩·LTM v2 버전 관리 구현. 그러나 `p4_memory.py:135-168`이 변경 감지 직후 `stm_inbox.content_hash`를 변조 해시로 덮어써, 기존 LTM 없는 상태에서 구 ID 단독 승인 2회 재전송 시 **변조본이 LTM `active`로 승격**(`recheck-8baae0e.py`) |

---

## 3. 코드 외 감사 기록에서 확인된 결정적 실패 증거

### 3.1 "중복 0건" 보고와 실제 발행본 대조의 괴리 (`docs/audits/edge-review-8baae0e.md`)
- `8baae0e` 커밋의 `high-edge-candidates-2026-12-19.md`는 `docs/content-planning/` 기획 문서 103개와만 대조하고 "중복 0건, 과잉 보류 36건에서 10건 선별"이라 보고했다.
- 실제 발행본(`blog.daesan.ai/sitemap.xml` 77편, `posts.sqlite` 87행, 네이버 RSS 50건, 과거 TXT 394파일)과 재대조한 결과:
  - **우선 기획 3건**(#4 방부목 절단면 끝단 선택, #7 집성판 접착선 침하 구분, #8 목재나사 부분나사산)만 즉시 신규 기획 가치가 있었고,
  - **6건은 각도 수정**(1·2번 통합 + **Soudal TDS '표면막 형성 8분'을 '작업시간 8분'으로 오기한 치명적 오류** + 해외 AZEK 외장 PVC 조건을 국내 실내 몰딩에 옮길 위험 적발),
  - **1건은 기존 글 보강**(#3 방부목 끝단 라벨)으로 하향됐다.
  - 심지어 10선 중 1·2·6번 원자료는 '보류'가 아니라 원래 '검토 대기' 상태였다.

### 3.2 스키마 고도화의 역설 — 회수율 하락과 과장 유입
- `docs/audits/daesan-schema-intent-audit-2026-11-24.md`: 운영 위키 5개 표본 대조 결과, 타사 판매자 문의를 "재작업 사건"으로 과장, 단일 원문 밖 식물 분류 임의 정정, 목모보드 중량표(`600×1200=9kg`)와 가격표(`600×600`)가 뒤섞여 **`600×600=9kg`**으로 규격 오염 발생.
- `HANDOFF.md:40-44` (`holdout-six` 6건 비교): 동일 Gemini 2.5 Flash에서 스키마 보강 프롬프트를 돌렸더니 **필수 근거 회수가 현행 8/18 → 보강 7/18로 오히려 하락**했고, 원문 지지 후보 **65개가 허용 유형 불일치로 보류**되며 새 과장 1건이 추가 발생했다.
- `HANDOFF.md:231-240` (`2차-지식-생성-*` 17건 감사): 원문 요약 자체는 맞았으나 **단일 사례에서 끌어낸 일반화·체크포인트에 출처 태그를 붙여 검증된 사실처럼 위장**하는 구조적 오류가 반복됐다.

### 3.3 운영 검색 인프라의 실측 부채
- `docs/audits/vector-coverage-2026-12-15.md`: 운영 위키 8,141 `.md` 중 LanceDB `wiki_chunks_v2`와 대응되지 않는 **`no_id`가 2,856개(35.1%)**, 특히 **상담 출처 311개 전원(1,862청크)이 벡터 색인에서 누락**되어 있었고, 동명 스템 충돌 287그룹(581파일)이 확인됐다.
- 이 근본 원인은 2.1절에서 포렌식 확인한 **`ingest.ts:1319,2948`과 `wiki-page-delete.ts:76`의 bare stem 불일치**로 아직 코드 수준에서 완전히 닫히지 않았다.

---

## 4. 1차 독립 연구 대비 관점 변화 기록 (Prior → Posterior)

`01-independent-research.md` 작성 시점(사전 가설)과 2단계 코드 실사 이후(사후 확인) 달라진 점과 유지된 점을 투명하게 구분한다.

| 항목 | 1차 독립 연구 (사전 가설) | 2단계 코드 감사 (사후 실측) | 변경 여부 및 이유 |
|---|---|---|---|
| **가장 큰 병목** | `[외부 노이즈 + 내부 파편] → 검증된 조건부 역전 기획`의 **판별·검증 게이트 부재** | **강화 유지** — 실제로 기존 엔진은 판별 게이트를 형식 점수(55~60점 자동 주입)와 빈 중복 배열로 대체해, 진짜 검증은 사람이 수동으로 다시 해야 했다. | **유지 (확신도 70% → 92%)** |
| **기존 검색 인프라 상태** | 내부 위키·검색 인프라는 기본 작동할 것으로 추정 | SQLite FTS5 한글 2-gram·이중시간성은 잘 구현됐으나, **벡터 35% 누락(상담 311건 전원 누락) + MCP `include_content` 유실 + bare stem 불일치**라는 즉시 수리할 기초 결함이 존재함. | **상향 수정** — 신규 엔진 개발을 멈추되, 운영 검색/MCP의 3개 기초 결함은 우선 정리 대상 |
| **개발자의 기술 제안(Agentic GraphRAG)** | 일반론적으로 과잉 투자 가능성이 높다고 예측 | 실제로는 **실행된 라이브 LLM이 0회**이고, 그래프 탐색 순기여도(Ablation)도 0건이며, 오케스트레이터 루프백에 비평 전달조차 빠진 미완성 오프라인 프로토타입임이 코드로 확인됨. | **강화 유지 (폐기 권고 확정)** |
| **대표 선호·품목 경계** | 미확인 | `selection-criteria.md`·`selection-rules.md`에서 **핵심 독자(시공업자·구매담당)**, **핵심 품목(석고·목재·단열·도어·창호)**, **결론 필수("단정 금지로 끝내지 마라")**, **Threads 단독 배제**라는 명확한 1차 가이드라인이 이미 존재함을 확인. | **중요 보완** — 3~6단계 설계에 대산 핵심 품목과 4대 시리즈(TOP/호구방지/현장이슈/알고보면상식) 제약을 정식 반영 |
