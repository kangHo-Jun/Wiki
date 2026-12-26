# 대산 20x 지식 엔진 — 개발 하네스 운영 가이드

- 경로: `outputs/daesan-nextgen-harness/`
- 목적: P1(문서 ID·이중시간성) → P3(7대 관계 GraphRAG) → LangGraph 자율 에이전트 개발 전 과정에서 **운영 위키/DB 무접촉·비공개 유출 0%·회귀 0건·석고보드 정교도 우위**를 매 변경마다 자동으로 검증하는 개발 하네스다.

---

## 1. 하네스 구성 요소

| 파일 | 역할 |
| --- | --- |
| `safety_guard.py` | 운영 경로(`~/LLMWiki`, `daesan-wiki-sync`, `raw/sources`) 접근 즉시 차단 트립와이어 + Git 작업트리 스냅샷 + 전 구간 비공개(`w*`) 유출 방화벽(`PrivacyFirewall`) |
| `sandbox.py` | 실제 YAML frontmatter가 포함된 격리 마크다운 프로젝트(17개 파일, 2024년 구단가 의도적 최신 `mtime` 트랩 포함) + 격리 SQLite 원장 자동 생성·정리 |
| `adapters.py` | 실제 P1(Rust/TS), P3(SQLite GraphRAG), 실전 LLM(`detective`/`critic`)을 TDD·하네스에 끼워 넣는 표준 인터페이스 및 강제 방화벽 래퍼 |
| `run_harness.py` | 5단계 원커맨드 통합 실행기 (`doctor` → `sandbox` → `regression` → `tdd` → `gypsum`) + `runs/latest.json` 및 `runs/HISTORY.md` 자동 누적 |

---

## 2. 실행 명령

```sh
cd /Users/zart/Projects/llm_wiki

# 전체 5단계 게이트 실행 (기본)
python3 -B outputs/daesan-nextgen-harness/run_harness.py --mode all

# 격리 마크다운/SQLite 샌드박스를 디스크에 유지해 P1/Rust 수동 점검에 사용
python3 -B outputs/daesan-nextgen-harness/run_harness.py --mode sandbox --keep-sandbox

# 개별 단계 실행
python3 -B outputs/daesan-nextgen-harness/run_harness.py --mode doctor
python3 -B outputs/daesan-nextgen-harness/run_harness.py --mode regression
python3 -B outputs/daesan-nextgen-harness/run_harness.py --mode tdd
python3 -B outputs/daesan-nextgen-harness/run_harness.py --mode gypsum
```

---

## 3. 단계별 개발 승격 기준 (Gate Promotion)

1. **P1 완료 기준**: `regression` 전체 PASS + `sandbox`로 생성한 실제 마크다운 파일(동명 `spec.md`, 최신 `mtime` 구단가)을 P1 검색·벡터 코드에 연결했을 때 Suite 1 전체 PASS.
2. **P3 완료 기준**: 실제 SQLite 7대 관계 원장을 `adapters.py`에 연결했을 때 Suite 2·3 전체 PASS.
3. **LangGraph + 실전 LLM 완료 기준**: 실제 생성/비판 모델을 `GuardedWorkflowAdapter`로 감싸 실행했을 때 `PrivacyFirewall` 차단률 100%, 예산 초과 폭주 0건, Suite 4·5·6·7(석고보드 정교도 격차 +45점 이상) 전체 PASS.
