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
    supersedes   TEXT,
    body         TEXT NOT NULL,
    terms_2gram  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_docs_stem ON docs(stem);
CREATE INDEX IF NOT EXISTS idx_docs_supersedes ON docs(supersedes);

-- Keep the metadata scan off the pages containing Markdown bodies.
CREATE INDEX IF NOT EXISTS idx_docs_snapshot ON docs(rel_path, mtime_ns, size_bytes);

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
