# flow.py 독립 리뷰 및 v2 개선 보고 · 2026-12-17

운영 위키(`~/LLMWiki/daesan-wiki-sync/wiki`, `raw/sources`, `.llm-wiki`), 기존 `db/` 스냅샷 및 이전 실험 폴더(`daesan-engine-2026-12-16`, `daesan-auto-2026-12-16`, `daesan-value-2026-12-17`)는 수정하지 않고 `outputs/daesan-flow-2026-12-17/` 안에서만 보강했다.

## v1 코드·스키마 리뷰에서 발견한 위험과 수정 내역

1. **심사 전 기존 후보·평가 선제 삭제 (`flow.py` v1)**
   - 모델 호출 전 `delete from candidate`, `delete from evaluation`을 실행해 타임아웃·CLI 오류·부분 응답·프로세스 중단 시 기존 정상 후보가 영구 소실되는 구조였다.
   - 수정: `evaluate()` 및 응답 검증이 성공한 뒤에만 단일 트랜잭션으로 `evaluation`/`candidate`를 교체한다. 실패 시 기존 정상 행을 보존하고 `evaluation_history`에 `evaluation_failed` 이벤트를 추가한다. 기존 평가가 없는 경우에만 `evaluation`에 `실패` 상태로 기록하며 `candidate`에는 넣지 않는다.
2. **동시 실행 잠금 부재**
   - `engine.py`와 달리 `flow.py`에는 잠금이 없어 중복 실행 시 SQLite 경합 및 외부 모델 중복 호출 위험이 있었다.
   - 수정: `acquire_lock()`으로 `flow.lock`에 비차단 배타 잠금(`fcntl.flock`)을 적용했다.
3. **감사 메타데이터 및 캐시 무효화 키 부족**
   - 기존 `evaluation`은 `(source_hash, proposal_hash)`만 저장해 프롬프트·심사 버전·검색 기준·모델이 바뀌어도 재심사되지 않았다.
   - 수정: `review_version`, `prompt_hash`, `index_hash`, `model`, `status_reason`, `evaluated_at` 컬럼과 append-only `evaluation_history` 테이블을 추가했다. 기존 v1 DB는 `ensure_schema()`가 데이터 삭제 없이 `ALTER TABLE`로 마이그레이션한다.
4. **응답 형식 검증 및 교차 ID 중복 방지**
   - `record` 메타데이터(`digest`), 정확한 키 집합, 불리언 타입, 빈 문자열·과도한 길이의 `reason`을 엄격히 검증한다.
   - `candidate`에 `proposal_fingerprint`(정규화된 가설+행동 해시)를 저장해 다른 글 ID에서 동일 제안이 중복 승인되지 않도록 보류(`duplicate_candidate_of_<id>`)한다.
5. **입력 삭제·출처 변조 탐지**
   - 기존 평가에 있던 ID의 `inbox` 파일이 사라지거나 `accept()` 무결성 검증을 통과하지 못하면 `evaluation_history`에 `stale_missing` / `source_tampered`로 기록한다.
6. **검색 점수·로컬 신호·모델 판단·근거 사실 분리**
   - `issue` JSON 안에 `search_scores_public`, `local_hits`, `local_findings`, `decision_flags`, `reasons`, `review_digest`를 분리 저장한다. 검색 점수나 판단 축 일치는 보류 신호이지 사실 근거로 취급하지 않는다.

## 기존 583건 가치 평가와 `flow.py` v2 범위 비교

| 항목 | `daesan-value-2026-12-17` | `flow.py` v2 |
| --- | --- | --- |
| 비교 대상 | 보관 394 + 발행 87 + 예약 12 + 초안 5 + 과거 지식 56 + 공개 원문 29 (총 583건, 중복 포함) | 공개 발행(`p*`)·보관(`b*`) 각 상위 3개 발췌 외부 심사, 비공개(`w*`) 로컬 검사 |
| 비공개 중복 탐지 | 문자 3-gram(`>=0.78`), 부분 문자열, 8개 대산 판단 축 교집합 | 기존 코사인(`>=0.18`) + 문자 3-gram(`>=0.78`) + 부분 문자열(12자+) + 8개 판단 축 교집합 (`local_check.py`) + 선택적 전체 로컬 코퍼스 스캔(`local_corpus_fn`) |
| 외부 전송 보안 | 공개 29편만 의미 대조 | `w*` 키 제외 + `scrub()` + `assert_no_private_leak()`로 24자 이상 비공개 스팬 유출 시 즉시 예외 |
| 실패·이력 보존 | 전체 DB 원자적 재생성 | 기존 정상 후보 보존 + `evaluation_history` append-only 기록 |
| 심사 독립성 | 같은 계열 모델 2회 + 로컬 분기 | 생성기 심사 + 별도 가치 심사(같은 계열), Claude 반박은 단독 거부권 없음 |

## 검증 결과 및 미확인 범위

- `python3 -B test_flow_suite.py`: **10/10 통과** (정상 승인 및 재실행 무호출, 타임아웃/CLI 실패 시 기존 후보 보존 및 재시도 복구, 부분/잘못된 응답 7종 거절, 검색 기준 `index_hash` 변경 무효화, `flow.lock` 동시 실행 차단, 교차 ID 중복 차단, 입력 삭제·변조 탐지, 비공개 바꿔쓰기 판단 축 탐지 및 프롬프트 유출 차단, 게이트 거절 9조건, 기존 v1 `db/candidates.sqlite` 무손실 마이그레이션 및 `PRAGMA integrity_check=ok`).
- 기존 `test_flow.py`는 `daesan-auto-2026-12-16/indexing.py`가 import 시점에 `~/Documents/Codex/2026-09-11/new-chat-2/outputs/blog-pipeline/posts.sqlite`와 `~/LLMWiki/daesan-wiki-sync/raw/sources/daesan3833-blog`를 즉시 열기 때문에, 해당 경로가 연결되지 않은 현재 환경에서는 실행하지 못했다.
- 미확인 항목:
  - 이전에 발굴·심사·규칙 검색에 쓰이지 않은 **독립 동결 표본**에서의 오탐/누락률
  - 실제 Codex·Claude CLI를 연결한 v2 라이브 종단 간(end-to-end) 실행
  - 실제 독자 오해 빈도, 현장 결과, 콘텐츠 성과

## 실행 명령

```sh
cd /Users/zart/Projects/llm_wiki/outputs/daesan-flow-2026-12-17
python3 -B test_flow_suite.py
```

라이브 `flow.py` / `test_flow.py` 실행은 `posts.sqlite` 및 `raw/sources/daesan3833-blog` 읽기 접근과 인증된 CLI 환경이 필요하다.
