"""Reference implementation & benchmark for SQLite FTS5 + Korean 2-gram derived index.

Compares O(N) full-directory Markdown scan (current search.rs behavior) against
an incremental SQLite FTS5 derived index on a synthetic 10,000-file Markdown corpus
in a temporary directory. Never touches production wiki files.
"""
import hashlib
import os
import re
import sqlite3
import tempfile
import time
from pathlib import Path

STOP_WORDS = {
    "的", "是", "了", "什么", "在", "有", "和", "与", "对", "从",
    "the", "is", "a", "an", "what", "how", "are", "was", "were",
    "do", "does", "did", "be", "been", "being", "have", "has", "had",
    "it", "its", "in", "on", "at", "to", "for", "of", "with", "by",
    "this", "that", "these", "those",
    "무엇", "어떻게", "어떤", "어디", "언제", "얼마", "인가", "인가요",
    "있나요", "입니까", "하는", "되는", "대한", "관한", "통해", "위해",
    "경우", "때문", "정도", "그리고", "하지만", "그러나", "또는", "곳인가",
}

KOREAN_PARTICLES = (
    "에서는", "에서도", "에서의", "으로는", "으로도", "에게서", "한테서",
    "부터는", "까지는", "보다는", "처럼은", "이라고는", "이라고",
    "인가요", "입니까", "에서", "에게", "한테", "으로", "까지", "부터", "보다", "처럼",
    "같이", "하고", "이나", "이며", "인가", "은", "는", "이", "가",
    "을", "를", "의", "에", "로", "와", "과", "도", "만",
)

SPLIT_RE = re.compile(r'[\s,，。！？、；：""\'\'（）()\-_/\\·~～…\[\]#*`|>]+')


def is_hangul(ch: str) -> bool:
    return '\uac00' <= ch <= '\ud7af'


def is_han(ch: str) -> bool:
    return '\u3400' <= ch <= '\u9fff'


def strip_korean_particle(token: str) -> str:
    for suffix in KOREAN_PARTICLES:
        if len(token) > len(suffix) and token.endswith(suffix):
            stem = token[:-len(suffix)]
            if len(stem) >= 2 and any(is_hangul(c) for c in stem):
                return stem
    return token


def tokenize_text(text: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()

    def add(tok: str) -> None:
        if tok and tok not in STOP_WORDS and tok not in seen:
            seen.add(tok)
            out.append(tok)

    for raw in SPLIT_RE.split(text.lower()):
        if len(raw) <= 1 or raw in STOP_WORDS:
            continue
        if any(is_han(c) for c in raw) and len(raw) > 2:
            for i in range(len(raw) - 1):
                add(raw[i:i + 2])
            add(raw)
        elif any(is_hangul(c) for c in raw):
            stem = strip_korean_particle(raw)
            if stem in STOP_WORDS:
                continue
            add(stem)
            if len(stem) >= 3:
                for i in range(len(stem) - 1):
                    add(stem[i:i + 2])
        else:
            add(raw)
    return out


def init_fts(db_path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(db_path)
    con.executescript("""
        PRAGMA journal_mode = WAL;
        PRAGMA synchronous = NORMAL;
        CREATE TABLE IF NOT EXISTS docs (
            rel_path     TEXT PRIMARY KEY,
            stem         TEXT NOT NULL,
            title        TEXT NOT NULL,
            mtime_ns     INTEGER NOT NULL,
            size_bytes   INTEGER NOT NULL,
            content_hash TEXT NOT NULL,
            body         TEXT NOT NULL,
            terms_2gram  TEXT NOT NULL
        );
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
    """)
    return con


def extract_title(content: str, fallback: str) -> str:
    for line in content.splitlines()[:15]:
        s = line.strip()
        if s.startswith('title:'):
            return s.split(':', 1)[1].strip().strip('"\'')
        if s.startswith('# '):
            return s[2:].strip()
    return fallback


def sync_fts(wiki_root: Path, con: sqlite3.Connection) -> tuple[int, int]:
    existing = {
        row[0]: (row[1], row[2])
        for row in con.execute('SELECT rel_path, mtime_ns, size_bytes FROM docs')
    }
    seen: set[str] = set()
    upserted = 0
    with con:
        for path in wiki_root.rglob('*.md'):
            rel = str(path.relative_to(wiki_root.parent))
            seen.add(rel)
            st = path.stat()
            if existing.get(rel) == (st.st_mtime_ns, st.st_size):
                continue
            body = path.read_text(encoding='utf-8')
            title = extract_title(body, path.stem)
            terms = ' '.join(tokenize_text(title + ' ' + body))
            chash = hashlib.sha256(body.encode('utf-8')).hexdigest()
            con.execute(
                """
                INSERT INTO docs(rel_path, stem, title, mtime_ns, size_bytes, content_hash, body, terms_2gram)
                VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(rel_path) DO UPDATE SET
                    stem=excluded.stem,
                    title=excluded.title,
                    mtime_ns=excluded.mtime_ns,
                    size_bytes=excluded.size_bytes,
                    content_hash=excluded.content_hash,
                    body=excluded.body,
                    terms_2gram=excluded.terms_2gram
                """,
                (rel, path.stem, title, st.st_mtime_ns, st.st_size, chash, body, terms),
            )
            upserted += 1

        deleted = [rel for rel in existing if rel not in seen]
        if deleted:
            con.executemany('DELETE FROM docs WHERE rel_path=?', [(r,) for r in deleted])
    return upserted, len(deleted)


def search_fts(con: sqlite3.Connection, query: str, limit: int = 20) -> list[tuple[str, str, float]]:
    tokens = tokenize_text(query)
    if not tokens:
        return []
    fts_expr = ' OR '.join(f'"{t}"' for t in tokens[:16])
    rows = con.execute(
        """
        SELECT d.rel_path, d.title, bm25(docs_fts, 0.0, 10.0, 2.0, 4.0) AS rank_score
        FROM docs_fts
        JOIN docs d ON d.rowid = docs_fts.rowid
        WHERE docs_fts MATCH ?
        ORDER BY rank_score
        LIMIT ?
        """,
        (fts_expr, limit),
    ).fetchall()
    return [(r[0], r[1], float(r[2])) for r in rows]


def search_full_scan(wiki_root: Path, query: str, limit: int = 20) -> list[tuple[str, float]]:
    tokens = tokenize_text(query)
    hits: list[tuple[str, float]] = []
    for path in wiki_root.rglob('*.md'):
        text = path.read_text(encoding='utf-8').lower()
        score = sum(1.0 for t in tokens if t in text)
        if score > 0:
            hits.append((str(path.relative_to(wiki_root.parent)), score))
    hits.sort(key=lambda x: (-x[1], x[0]))
    return hits[:limit]


def run_benchmark(num_docs: int = 10_000) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        wiki = root / 'wiki' / 'concepts'
        wiki.mkdir(parents=True)

        # Seed realistic target documents + filler documents
        targets = {
            'pocket-door.md': '---\ntitle: 포켓도어 수리 점검 접근\n---\n# 포켓도어 수리 점검 접근\n포켓도어 레일과 댐퍼 수리를 위해서는 상부 점검구 확보가 필수다.',
            'mdf-supply.md': '---\ntitle: MDF 공급처 및 하중 검토\n---\n# MDF 공급처 및 하중 검토\n두 거래처가 같은 원공장에서 MDF를 조달하면 하중 스펙과 납기 리스크가 겹친다.',
            'ladder-fee.md': '---\ntitle: 사다리차 대기료 기준\n---\n# 사다리차 대기료 기준\n현장 진입 지연 시 사다리차 대기료가 시간당 추가 청구된다.',
        }
        for fname, content in targets.items():
            (wiki / fname).write_text(content, encoding='utf-8')

        filler_tpl = (
            '---\ntitle: 건축자재 일반 노트 {i}\n---\n# 건축자재 일반 노트 {i}\n'
            '합판 각재 몰딩 필름 석고보드 단열재 시공 규격 및 발주 검토 메모 번호 {i}. '
            '현장 조건과 도면 치수를 대조해 마감 사양을 확인한다.\n'
        )
        for i in range(num_docs - len(targets)):
            (wiki / f'note-{i:05d}.md').write_text(filler_tpl.format(i=i), encoding='utf-8')

        db_path = root / 'search-fts.sqlite'
        con = init_fts(db_path)

        t0 = time.perf_counter()
        upserted, deleted = sync_fts(root / 'wiki', con)
        build_ms = (time.perf_counter() - t0) * 1000

        t0 = time.perf_counter()
        upserted2, deleted2 = sync_fts(root / 'wiki', con)
        noop_sync_ms = (time.perf_counter() - t0) * 1000

        queries = [
            ('포켓도어의 수리방법을 어떻게 확인하나요?', 'wiki/concepts/pocket-door.md'),
            ('MDF의 하중과 원공장 조달', 'wiki/concepts/mdf-supply.md'),
            ('사다리차에서 대기료는 얼마인가요?', 'wiki/concepts/ladder-fee.md'),
        ]

        print(f'Corpus: {num_docs} markdown files')
        print(f'Initial FTS5 build: {build_ms:.1f} ms (upserted={upserted}, deleted={deleted})')
        print(f'Incremental no-op sync: {noop_sync_ms:.1f} ms (upserted={upserted2}, deleted={deleted2})')
        print(f'FTS5 DB size: {db_path.stat().st_size / (1024 * 1024):.2f} MB')

        fts_times = []
        scan_times = []
        for q, expected in queries:
            t0 = time.perf_counter()
            fts_res = search_fts(con, q, limit=5)
            fts_ms = (time.perf_counter() - t0) * 1000
            fts_times.append(fts_ms)
            top_paths = [r[0] for r in fts_res]
            assert top_paths and top_paths[0] == expected, f'FTS top-1 mismatch for {q}: {top_paths[:3]}'

            t0 = time.perf_counter()
            scan_res = search_full_scan(root / 'wiki', q, limit=5)
            scan_ms = (time.perf_counter() - t0) * 1000
            scan_times.append(scan_ms)
            assert any(r[0] == expected for r in scan_res), f'Scan missed {expected}'

            print(f'  Query "{q}": FTS5={fts_ms:.2f}ms (top1 OK) vs FullScan={scan_ms:.1f}ms ({scan_ms/fts_ms:.1f}x faster)')

        avg_fts = sum(fts_times) / len(fts_times)
        avg_scan = sum(scan_times) / len(scan_times)
        print(f'Average query latency: FTS5={avg_fts:.2f}ms vs FullScan={avg_scan:.1f}ms (speedup={avg_scan/avg_fts:.1f}x)')
        con.close()


if __name__ == '__main__':
    run_benchmark(10_000)
