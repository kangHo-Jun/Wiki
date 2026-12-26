# SQLite FTS5 파생 검색 인덱스 및 LanceDB 연결 풀링 설계 · 2026-12-18

## 문제 요약

- 현재 `src-tauri/src/commands/search.rs`는 매 검색 요청마다 `WalkDir`로 `wiki/` 아래 최대 10,000개 `.md` 파일을 동기적으로 전부 읽는다(`fs::read_to_string`).
- `src-tauri/src/commands/vectorstore.rs`는 매 호출마다 `lancedb::connect()`를 새로 열어 테이블 메타데이터를 다시 로드한다.
- 실측(`outputs/search-latency.log`): 웜 `1.05~2.59초`, 유휴 후 `240초` 타임아웃 2회 연속.

## 설계 원칙

1. **Markdown이 정본(SSOT), SQLite FTS5는 파생 인덱스**: `.llm-wiki/search-fts.sqlite`는 언제든 삭제·재구축 가능하며 운영 `wiki/` 파일을 수정하지 않는다.
2. **상대 경로 기반 정규 `page_id`**: 파일 스템 충돌을 없애기 위해 `rel_path`(예: `wiki/concepts/pocket-door.md`)를 기본 키로 사용하고 `stem`은 기존 LanceDB v2 호환용 보조 컬럼으로 둔다.
3. **한국어/CJK 검색 품질 확보**: 원문 텍스트와 별도로 조사 제거 + 한글/한자 2-gram으로 사전 분절한 `terms_2gram` 컬럼을 FTS5에 함께 색인해 `bm25()`로 순위를 매긴다.
4. **증분 동기화**: `(mtime_ns, size_bytes)`가 바뀐 파일만 재파싱·재색인하고, 디스크에서 삭제된 파일은 자동 정리한다.

## SQLite FTS5 스키마 (`.llm-wiki/search-fts.sqlite`, WAL 모드)

```sql
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;

CREATE TABLE IF NOT EXISTS docs (
    rel_path     TEXT PRIMARY KEY,
    stem         TEXT NOT NULL,
    title        TEXT NOT NULL,
    page_type    TEXT NOT NULL DEFAULT '',
    mtime_ns     INTEGER NOT NULL,
    size_bytes   INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    valid_from   TEXT,
    valid_to     TEXT,
    updated_at   TEXT,
    body         TEXT NOT NULL,
    terms_2gram  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_docs_stem ON docs(stem);

CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(
    rel_path UNINDEXED,
    title,
    body,
    terms_2gram,
    content='docs',
    content_rowid='rowid',
    tokenize='unicode61 remove_diacritics 2'
);

CREATE TRIGGER IF NOT EXISTS docs_ai AFTER INSERT ON docs BEGIN
    INSERT INTO docs_fts(rowid, rel_path, title, body, terms_2gram)
    VALUES (new.rowid, new.rel_path, new.title, new.body, new.terms_2gram);
END;

CREATE TRIGGER IF NOT EXISTS docs_ad AFTER DELETE ON docs BEGIN
    INSERT INTO docs_fts(docs_fts, rowid, rel_path, title, body, terms_2gram)
    VALUES ('delete', old.rowid, old.rel_path, old.title, old.body, old.terms_2gram);
END;

CREATE TRIGGER IF NOT EXISTS docs_au AFTER UPDATE ON docs BEGIN
    INSERT INTO docs_fts(docs_fts, rowid, rel_path, title, body, terms_2gram)
    VALUES ('delete', old.rowid, old.rel_path, old.title, old.body, old.terms_2gram);
    INSERT INTO docs_fts(rowid, rel_path, title, body, terms_2gram)
    VALUES (new.rowid, new.rel_path, new.title, new.body, new.terms_2gram);
END;
```

## Rust 적용 단계 (`src-tauri/`)

1. `src-tauri/Cargo.toml`: `rusqlite = { version = "0.32", features = ["bundled"] }` 추가 (내장 SQLite3에 FTS5 포함).
2. `src-tauri/src/commands/search.rs`:
   - `sync_fts_index(project_path)`가 `WalkDir`로 `(rel_path, mtime_ns, size_bytes)`만 스캔해 변경·신규·삭제분만 반영(정상 웜 상태에서 파일 본문 읽기 0회).
   - `search_fts(project_path, query, limit)`가 `tokenize_query` 결과로 FTS5 `MATCH` + `bm25(docs_fts, 0.0, 10.0, 2.0, 4.0)` 실행.
   - 기존 `apply_rrf_scores`에 `token_rank`로 그대로 투입(외부 API/MCP 계약 무변경).
3. `src-tauri/src/commands/vectorstore.rs`:
   - `OnceLock<tokio::sync::RwLock<HashMap<String, lancedb::Connection>>>`로 프로젝트별 LanceDB 연결 캐싱.
   - 연결 오류 시 캐시 항목 제거 후 1회 재연결.

## 검증 참조 구현

`scripts/fts5_search_prototype.py`에서 위 스키마와 한국어 2-gram 토크나이저를 10,000개 합성 Markdown 코퍼스로 직접 계측해 `WalkDir` 풀스캔 대비 속도 향상과 한국어 조사 변형 회수율을 검증한다.
