use super::*;
use rusqlite::{params, Connection, Transaction, TransactionBehavior};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeSet, HashMap},
    fs,
    time::{Duration, UNIX_EPOCH},
};
use walkdir::{DirEntry, WalkDir};

type IndexResult<T> = Result<T, Box<dyn std::error::Error>>;
type Ranks = BTreeMap<String, usize>;

#[derive(Debug, Default)]
struct FrontmatterMeta {
    page_type: String,
    valid_from: Option<String>,
    valid_to: Option<String>,
    updated_at: Option<String>,
    supersedes: Option<String>,
}

fn is_valid_iso_date(value: &str) -> bool {
    let bytes = value.as_bytes();
    bytes.len() == 10
        && bytes[0..4].iter().all(u8::is_ascii_digit)
        && bytes[4] == b'-'
        && bytes[5..7].iter().all(u8::is_ascii_digit)
        && bytes[7] == b'-'
        && bytes[8..10].iter().all(u8::is_ascii_digit)
}

fn parse_iso_date(raw: &str) -> Option<String> {
    let cleaned = raw.trim().trim_matches(['"', '\'']).trim();
    if is_valid_iso_date(cleaned) {
        Some(cleaned.to_string())
    } else {
        None
    }
}

fn normalize_supersedes(raw: &str) -> Option<String> {
    let cleaned = raw
        .trim()
        .trim_matches(['"', '\''])
        .trim()
        .replace('\\', "/");
    if cleaned.is_empty()
        || cleaned.starts_with('/')
        || cleaned.ends_with('/')
        || cleaned.contains("//")
        || cleaned.split('/').any(|s| s == "." || s == "..")
    {
        return None;
    }
    Some(cleaned)
}

fn parse_frontmatter_meta(body: &str) -> FrontmatterMeta {
    let mut meta = FrontmatterMeta::default();
    let mut lines = body.lines();
    if lines.next().map(str::trim) != Some("---") {
        return meta;
    }
    let mut fallback_updated: Option<String> = None;
    for line in lines {
        let trimmed = line.trim();
        if trimmed == "---" {
            break;
        }
        let Some((key, val)) = trimmed.split_once(':') else {
            continue;
        };
        let key = key.trim();
        let val = val.trim();
        match key {
            "type" => {
                meta.page_type = val.trim_matches(['"', '\'']).trim().to_string();
            }
            "valid_from" => {
                meta.valid_from = parse_iso_date(val);
            }
            "valid_to" => {
                meta.valid_to = parse_iso_date(val);
            }
            "updated_at" => {
                meta.updated_at = parse_iso_date(val);
            }
            "updated" => {
                fallback_updated = parse_iso_date(val);
            }
            "supersedes" => {
                meta.supersedes = normalize_supersedes(val);
            }
            _ => {}
        }
    }
    if meta.updated_at.is_none() {
        meta.updated_at = fallback_updated;
    }
    meta
}

/// Return current UTC calendar date as `YYYY-MM-DD` using stdlib only.
fn today_iso_date() -> String {
    let secs = std::time::SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0);
    let z = secs.div_euclid(86_400) + 719_468;
    let era = z.div_euclid(146_097);
    let doe = (z - era * 146_097) as u64;
    let yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365;
    let y = (yoe as i64) + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = if m <= 2 { y + 1 } else { y };
    format!("{year:04}-{m:02}-{d:02}")
}

/// Safely upgrade pre-P1 SQLite FTS databases in place without losing rows.
pub(super) fn ensure_temporal_columns(db: &Connection) -> rusqlite::Result<()> {
    let mut has_supersedes = false;
    {
        let mut stmt = db.prepare("PRAGMA table_info(docs)")?;
        let mut rows = stmt.query([])?;
        while let Some(row) = rows.next()? {
            if row.get::<_, String>(1)? == "supersedes" {
                has_supersedes = true;
                break;
            }
        }
    }
    if !has_supersedes {
        db.execute("ALTER TABLE docs ADD COLUMN supersedes TEXT", [])?;
        // Ensure external-content FTS5 index is synchronized before touching docs rows,
        // then force frontmatter re-parse for legacy P0 rows on the next sync.
        let _ = db.execute("INSERT INTO docs_fts(docs_fts) VALUES('rebuild')", []);
        db.execute("UPDATE docs SET mtime_ns = -1", [])?;
    }
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_docs_supersedes ON docs(supersedes)",
        [],
    )?;
    Ok(())
}

/// Check bi-temporal validity at `as_of` (YYYY-MM-DD), ignoring file mtime.
/// Rejects inverted ranges (`valid_from > valid_to`), out-of-window docs,
/// and docs superseded by another doc that is active at `as_of` (cycle-safe).
fn is_doc_valid_at(
    tx: &Transaction<'_>,
    rel_path: &str,
    valid_from: Option<&str>,
    valid_to: Option<&str>,
    as_of: &str,
    visited: &mut BTreeSet<String>,
) -> rusqlite::Result<bool> {
    if let (Some(vf), Some(vt)) = (valid_from, valid_to) {
        if vf > vt {
            return Ok(false);
        }
    }
    if let Some(vf) = valid_from {
        if as_of < vf {
            return Ok(false);
        }
    }
    if let Some(vt) = valid_to {
        if as_of > vt {
            return Ok(false);
        }
    }
    if !visited.insert(rel_path.to_string()) {
        // Cycle detected in `supersedes` chain — fail closed safely without looping.
        return Ok(false);
    }

    let mut stmt = tx.prepare_cached(
        "SELECT rel_path, valid_from, valid_to FROM docs WHERE supersedes = ?",
    )?;
    let replacements: Vec<(String, Option<String>, Option<String>)> = stmt
        .query_map([rel_path], |row| Ok((row.get(0)?, row.get(1)?, row.get(2)?)))?
        .collect::<Result<Vec<_>, _>>()?;

    for (rep_path, rep_vf, rep_vt) in replacements {
        if rep_path == rel_path {
            // Self-supersedes is invalid; do not treat as active replacement.
            continue;
        }
        if visited.contains(&rep_path) {
            // Cyclic supersedes chain — do not let a cycle hide both docs silently or loop.
            continue;
        }
        if is_doc_valid_at(
            tx,
            &rep_path,
            rep_vf.as_deref(),
            rep_vt.as_deref(),
            as_of,
            visited,
        )? {
            return Ok(false);
        }
    }
    visited.remove(rel_path);
    Ok(true)
}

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
    ensure_temporal_columns(db)?;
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
        let mut upsert = tx.prepare(
            "INSERT INTO docs(rel_path,stem,title,page_type,mtime_ns,size_bytes,content_hash,valid_from,valid_to,updated_at,supersedes,body,terms_2gram)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(rel_path) DO UPDATE SET
            stem=excluded.stem,title=excluded.title,page_type=excluded.page_type,
            mtime_ns=excluded.mtime_ns,size_bytes=excluded.size_bytes,content_hash=excluded.content_hash,
            valid_from=excluded.valid_from,valid_to=excluded.valid_to,updated_at=excluded.updated_at,
            supersedes=excluded.supersedes,body=excluded.body,terms_2gram=excluded.terms_2gram",
        )?;
        for (rel, ns, size) in files {
            if old.remove(&rel) == Some((ns, size)) {
                continue;
            }
            let body = fs::read_to_string(Path::new(project).join(&rel))?;
            reads += 1;
            let stem = file_stem(&rel);
            let title = extract_title(&body, &format!("{stem}.md"));
            let fm = parse_frontmatter_meta(&body);
            let terms = format!(
                "{} {}",
                stem,
                tokenize_query(&format!("{stem} {title} {body}")).join(" ")
            );
            let hash = format!("{:x}", Sha256::digest(body.as_bytes()));
            upsert.execute(params![
                rel,
                stem,
                title,
                fm.page_type,
                ns,
                size,
                hash,
                fm.valid_from,
                fm.valid_to,
                fm.updated_at,
                fm.supersedes,
                body,
                terms
            ])?;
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
    as_of: Option<&str>,
    vectors: &mut Vec<PageVectorResult>,
) -> IndexResult<(Vec<ProjectSearchResult>, Ranks)> {
    // Default (None) filters by today's date so expired/superseded docs do not leak.
    // Pass Some("all") to explicitly bypass temporal filtering.
    let effective_as_of: Option<String> = match as_of {
        Some(raw) if raw.eq_ignore_ascii_case("all") => None,
        Some(date) => {
            if !is_valid_iso_date(date) {
                return Err(format!("as_of must be YYYY-MM-DD or 'all', got {date}").into());
            }
            Some(date.to_string())
        }
        None => Some(today_iso_date()),
    };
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
    ensure_temporal_columns(&db)?;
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
            + CASE WHEN lower(d.stem)=?1 THEN ?2 ELSE 0 END AS score,
            d.valid_from, d.valid_to
            FROM docs_fts JOIN docs d ON d.rowid=docs_fts.rowid
            WHERE docs_fts MATCH ?3 ORDER BY score DESC,d.rel_path",
        )?;
        let mut rows = stmt.query(params![phrase, FILENAME_EXACT_BONUS, clauses.join(" OR ")])?;
        while let Some(row) = rows.next()? {
            let rel: String = row.get(0)?;
            let vf: Option<String> = row.get(2)?;
            let vt: Option<String> = row.get(3)?;
            if let Some(date) = effective_as_of.as_deref() {
                let mut visited = BTreeSet::new();
                if !is_doc_valid_at(&tx, &rel, vf.as_deref(), vt.as_deref(), date, &mut visited)? {
                    continue;
                }
            }
            if selected.len() < limit {
                selected.push((rel.clone(), row.get::<_, f64>(1)?, None));
            }
            ranks.insert(rel, ranks.len() + 1);
        }
    }

    // Resolve vector candidates:
    // 1. Canonical project-relative path (`wiki/.../file.md`) matches `docs.rel_path` directly.
    // 2. Legacy stem (`file`) resolves ONLY when unambiguous (`count(*) = 1`).
    // 3. When both legacy and canonical vectors exist for the same page, prefer canonical.
    let mut lookup_rel =
        tx.prepare("SELECT rel_path, valid_from, valid_to FROM docs WHERE rel_path=?")?;
    let mut lookup_stem = tx.prepare(
        "SELECT min(rel_path), min(valid_from), min(valid_to) FROM docs WHERE stem=? HAVING count(*)=1",
    )?;
    let mut resolved_by_path: HashMap<String, (PageVectorResult, bool)> = HashMap::new();
    let mut resolved_order: Vec<String> = Vec::new();

    for mut v in vectors.drain(..) {
        let normalized_id = normalize_path(&v.id);
        let is_canonical = normalized_id.contains('/');
        let match_row: Option<(String, Option<String>, Option<String>)> = if is_canonical {
            let mut rows = lookup_rel.query([&normalized_id])?;
            match rows.next()? {
                Some(row) => Some((row.get(0)?, row.get(1)?, row.get(2)?)),
                None => None,
            }
        } else {
            let mut rows = lookup_stem.query([&normalized_id])?;
            match rows.next()? {
                Some(row) => Some((row.get(0)?, row.get(1)?, row.get(2)?)),
                None => None,
            }
        };

        let Some((path, vf, vt)) = match_row else {
            continue;
        };
        if let Some(date) = effective_as_of.as_deref() {
            let mut visited = BTreeSet::new();
            if !is_doc_valid_at(&tx, &path, vf.as_deref(), vt.as_deref(), date, &mut visited)? {
                continue;
            }
        }
        v.id = path.clone();
        match resolved_by_path.get(&path) {
            Some((_, existing_is_canonical)) if *existing_is_canonical && !is_canonical => {
                // Keep canonical rel_path vector over legacy stem vector.
            }
            Some(_) => {
                resolved_by_path.insert(path, (v, is_canonical));
            }
            None => {
                resolved_order.push(path.clone());
                resolved_by_path.insert(path, (v, is_canonical));
            }
        }
    }

    let mut resolved = Vec::with_capacity(resolved_order.len());
    for path in resolved_order {
        if let Some((v, _)) = resolved_by_path.remove(&path) {
            if !selected.iter().any(|(rel, _, _)| *rel == path) {
                selected.push((path, 0., Some(resolved.len())));
            }
            resolved.push(v);
        }
    }
    *vectors = resolved;

    let mut load = tx.prepare(
        "SELECT title, body, valid_from, valid_to, updated_at, supersedes FROM docs WHERE rel_path=?",
    )?;
    let mut results = Vec::new();
    for (path, score, idx) in selected {
        let (title, body, valid_from, valid_to, updated_at, supersedes): (
            String,
            String,
            Option<String>,
            Option<String>,
            Option<String>,
            Option<String>,
        ) = load.query_row([&path], |r| {
            Ok((
                r.get(0)?,
                r.get(1)?,
                r.get(2)?,
                r.get(3)?,
                r.get(4)?,
                r.get(5)?,
            ))
        })?;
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
            valid_from,
            valid_to,
            updated_at,
            supersedes,
        });
    }
    Ok((results, ranks))
}
