use super::*;
use rusqlite::{params, Connection, TransactionBehavior};
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    fs,
    time::{Duration, UNIX_EPOCH},
};
use walkdir::{DirEntry, WalkDir};

type IndexResult<T> = Result<T, Box<dyn std::error::Error>>;
type Ranks = BTreeMap<String, usize>;

// Read only file metadata in parallel. Bound the workers and avoid
// spawning threads for small projects. SQLite writes stay on one thread.
fn snapshot(project: &str) -> std::io::Result<Vec<(String, i64, u64)>> {
    let mut entries = Vec::new();
    for item in WalkDir::new(Path::new(project).join("wiki")) {
        let entry = item?;
        if entry.file_type().is_file()
            && entry.path().extension().and_then(|x| x.to_str()) == Some("md")
        {
            entries.push(entry);
        }
    }
    let scan = |batch: &[DirEntry]| -> std::io::Result<Vec<_>> {
        batch
            .iter()
            .map(|entry| {
                let meta = entry.metadata()?;
                let time = meta.modified()?;
                let ns = match time.duration_since(UNIX_EPOCH) {
                    Ok(d) => d.as_nanos() as i128,
                    Err(e) => -(e.duration().as_nanos() as i128),
                };
                // A lossy path or a literal backslash on Unix must not
                // resolve to another file when joined back to the root.
                let rel = entry
                    .path()
                    .strip_prefix(project)
                    .map_err(std::io::Error::other)?
                    .to_str()
                    .filter(|s| cfg!(windows) || !s.contains('\\'))
                    .ok_or_else(|| std::io::Error::other("unsupported wiki path"))?;
                Ok((
                    rel.replace(std::path::MAIN_SEPARATOR, "/"),
                    i64::try_from(ns).map_err(std::io::Error::other)?,
                    meta.len(),
                ))
            })
            .collect()
    };
    if entries.len() < 512 {
        return scan(&entries);
    }
    std::thread::scope(|scope| {
        let tasks: Vec<_> = entries
            .chunks(entries.len().div_ceil(4))
            .map(|batch| scope.spawn(move || scan(batch)))
            .collect();
        let mut files = Vec::with_capacity(entries.len());
        for task in tasks {
            files.extend(
                task.join()
                    .map_err(|_| std::io::Error::other("metadata worker failed"))??,
            );
        }
        Ok(files)
    })
}

// A partial walk must never be mistaken for deletions. Serialize snapshots
// before scanning, and roll back the entire delta on a walk or read error.
pub(super) fn sync_fts_index(db: &mut Connection, project: &str) -> IndexResult<usize> {
    let tx = db.transaction_with_behavior(TransactionBehavior::Immediate)?;
    let (mut old, files) = std::thread::scope(|scope| -> IndexResult<_> {
        let scan = scope.spawn(|| snapshot(project));
        let mut old = HashMap::new();
        {
            let mut stmt = tx.prepare("SELECT rel_path,mtime_ns,size_bytes FROM docs")?;
            let mut rows = stmt.query([])?;
            while let Some(row) = rows.next()? {
                old.insert(
                    row.get::<_, String>(0)?,
                    (row.get::<_, i64>(1)?, row.get::<_, u64>(2)?),
                );
            }
        }
        Ok((old, scan.join().map_err(|_| "metadata scan failed")??))
    })?;
    let mut reads = 0;
    {
        let mut upsert = tx.prepare("INSERT INTO docs(rel_path,stem,title,page_type,mtime_ns,size_bytes,content_hash,body,terms_2gram)
            VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(rel_path) DO UPDATE SET
            stem=excluded.stem,title=excluded.title,page_type=excluded.page_type,
            mtime_ns=excluded.mtime_ns,size_bytes=excluded.size_bytes,content_hash=excluded.content_hash,
            body=excluded.body,terms_2gram=excluded.terms_2gram")?;
        for (rel, ns, size) in files {
            if old.remove(&rel) == Some((ns, size)) {
                continue;
            }
            let body = fs::read_to_string(Path::new(project).join(&rel))?;
            reads += 1;
            let stem = file_stem(&rel);
            let title = extract_title(&body, &format!("{stem}.md"));
            let mut lines = body.lines();
            let kind = if lines.next() == Some("---") {
                lines
                    .take_while(|l| *l != "---")
                    .find_map(|l| l.strip_prefix("type:"))
                    .unwrap_or("")
                    .trim()
                    .trim_matches(['"', '\''])
            } else {
                ""
            };
            let terms = format!(
                "{} {}",
                stem,
                tokenize_query(&format!("{stem} {title} {body}")).join(" ")
            );
            let hash = format!("{:x}", Sha256::digest(body.as_bytes()));
            upsert.execute(params![rel, stem, title, kind, ns, size, hash, body, terms])?;
        }
    }
    for rel in old.keys() {
        tx.execute("DELETE FROM docs WHERE rel_path=?", [rel])?;
    }
    tx.commit()?;
    Ok(reads)
}

pub(super) fn search_fts(
    project: &str,
    query: &str,
    limit: usize,
    include_content: bool,
    vectors: &mut Vec<PageVectorResult>,
) -> IndexResult<(Vec<ProjectSearchResult>, Ranks)> {
    let root = Path::new(project);
    if !root.join("wiki").try_exists()? {
        vectors.clear();
        return Ok(Default::default());
    }
    let dir = root.join(".llm-wiki");
    fs::create_dir_all(&dir)?;
    let mut db = Connection::open(dir.join("search-fts.sqlite"))?;
    db.busy_timeout(Duration::from_secs(30))?;
    db.execute_batch(include_str!("schema.sql"))?;
    sync_fts_index(&mut db, project)?;
    let tx = db.transaction()?;
    let phrase = trim_query_punctuation(&query.to_lowercase());
    let mut tokens = tokenize_query(query);
    if tokens.is_empty() {
        tokens.push(phrase.clone());
    }
    // Quote each term independently so FTS operators in user input stay literal.
    let quote = |s: &str| format!("\"{}\"", s.replace('"', "\"\""));
    let mut clauses: Vec<_> = tokens
        .iter()
        .filter(|s| s.chars().any(char::is_alphanumeric))
        .take(256)
        .map(|s| quote(s))
        .collect();
    if phrase.split_whitespace().count() > 1 && !clauses.is_empty() {
        clauses.push(format!("{{title body}} : {}", quote(&phrase)));
    }
    let mut ranks = Ranks::new();
    let mut selected = Vec::new();
    if !clauses.is_empty() {
        let mut stmt = tx.prepare(
            "SELECT d.rel_path, -bm25(docs_fts,0.0,10.0,2.0,4.0)
            + CASE WHEN lower(d.stem)=?1 THEN ?2 ELSE 0 END AS score
            FROM docs_fts JOIN docs d ON d.rowid=docs_fts.rowid
            WHERE docs_fts MATCH ?3 ORDER BY score DESC,d.rel_path",
        )?;
        let mut rows = stmt.query(params![phrase, FILENAME_EXACT_BONUS, clauses.join(" OR ")])?;
        while let Some(row) = rows.next()? {
            let rel: String = row.get(0)?;
            if selected.len() < limit {
                selected.push((rel.clone(), row.get::<_, f64>(1)?, None));
            }
            ranks.insert(rel, ranks.len() + 1);
        }
    }
    // Keep all keyword ranks for RRF, but load bodies only for top hits and
    // vector candidates. A legacy stem shared by two pages is ambiguous.
    let mut lookup = tx.prepare("SELECT min(rel_path) FROM docs WHERE stem=? HAVING count(*)=1")?;
    let mut resolved = Vec::new();
    for v in vectors.drain(..) {
        let mut rows = lookup.query([&v.id])?;
        if let Some(row) = rows.next()? {
            let path: String = row.get(0)?;
            if !selected.iter().any(|(rel, _, _)| *rel == path) {
                selected.push((path, 0., Some(resolved.len())));
            }
            resolved.push(v);
        }
    }
    *vectors = resolved;
    let mut load = tx.prepare("SELECT title,body FROM docs WHERE rel_path=?")?;
    let mut results = Vec::new();
    for (path, score, idx) in selected {
        let (title, body): (String, String) =
            load.query_row([&path], |r| Ok((r.get(0)?, r.get(1)?)))?;
        let vector = idx.map(|i| &vectors[i]);
        let snippet = if let Some(v) = vector {
            build_vector_snippet(v)
        } else {
            let lower = body.to_lowercase();
            let anchor = if lower.contains(&phrase) {
                &phrase
            } else {
                tokens
                    .iter()
                    .find(|t| lower.contains(t.as_str()))
                    .unwrap_or(&phrase)
            };
            build_snippet(&body, anchor)
        };
        let title_match = vector.is_none()
            && token_match_score(&format!("{} {}", title, file_stem(&path)), &tokens) > 0;
        results.push(ProjectSearchResult {
            path,
            title,
            snippet,
            title_match,
            score,
            vector_score: vector.map(|v| v.score),
            images: extract_image_refs(&body),
            content: include_content.then_some(body),
        });
    }
    Ok((results, ranks))
}
