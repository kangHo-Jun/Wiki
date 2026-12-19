use std::collections::{BTreeMap, BTreeSet};
#[cfg(test)]
use std::fs;
use std::path::Path;

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
mod index;

use crate::commands::vectorstore;
use crate::panic_guard::run_guarded_async;

const DEFAULT_RESULTS: usize = 20;
const MAX_RESULTS: usize = 50;
const RRF_K: f64 = 60.0;
const FILENAME_EXACT_BONUS: f64 = 200.0;
const SNIPPET_CONTEXT: usize = 80;
const SEARCH_EMBEDDING_TIMEOUT_SECS: u64 = 8;

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SearchImageRef {
    pub url: String,
    pub alt: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ProjectSearchResult {
    pub path: String,
    pub title: String,
    pub snippet: String,
    pub title_match: bool,
    pub score: f64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub vector_score: Option<f32>,
    pub images: Vec<SearchImageRef>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub content: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub valid_from: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub valid_to: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub updated_at: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub supersedes: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ProjectSearchResponse {
    pub mode: String,
    pub results: Vec<ProjectSearchResult>,
    pub token_hits: usize,
    pub vector_hits: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SearchEmbeddingConfig {
    pub enabled: bool,
    pub endpoint: String,
    pub api_key: String,
    pub model: String,
    pub output_dimensionality: Option<u32>,
    /// Extra HTTP headers to send with every embedding request, e.g.
    /// `X-Model-Provider-Id: siliconflow` for the mify gateway.
    /// Reserved names (Authorization, Content-Type, Host,
    /// Content-Length, x-goog-api-key) are skipped — they're managed
    /// by the client.
    #[serde(default)]
    pub extra_headers: Option<BTreeMap<String, String>>,
}

#[tauri::command]
pub async fn search_project(
    project_path: String,
    query: String,
    top_k: Option<usize>,
    include_content: Option<bool>,
    query_embedding: Option<Vec<f32>>,
    embedding_config: Option<SearchEmbeddingConfig>,
    as_of: Option<String>,
) -> Result<ProjectSearchResponse, String> {
    run_guarded_async("search_project", async move {
        let query_embedding =
            resolve_query_embedding(&query, query_embedding, embedding_config).await?;
        search_project_inner(
            project_path,
            query,
            top_k.unwrap_or(DEFAULT_RESULTS),
            include_content.unwrap_or(false),
            query_embedding,
            as_of,
        )
        .await
    })
    .await
}

pub async fn resolve_query_embedding(
    query: &str,
    explicit_embedding: Option<Vec<f32>>,
    embedding_config: Option<SearchEmbeddingConfig>,
) -> Result<Option<Vec<f32>>, String> {
    if let Some(embedding) = explicit_embedding {
        return validate_query_embedding(embedding).map(Some);
    }
    let Some(cfg) = embedding_config else {
        return Ok(None);
    };
    if !cfg.enabled || cfg.endpoint.trim().is_empty() || cfg.model.trim().is_empty() {
        return Ok(None);
    }
    match fetch_embedding(query, &cfg).await {
        Ok(embedding) => validate_query_embedding(embedding).map(Some),
        Err(err) => {
            eprintln!("[Search] embedding disabled for this request: {err}");
            Ok(None)
        }
    }
}

fn validate_query_embedding(embedding: Vec<f32>) -> Result<Vec<f32>, String> {
    if embedding.is_empty() {
        return Err("queryEmbedding must not be empty".to_string());
    }
    if embedding.iter().any(|v| !v.is_finite()) {
        return Err("queryEmbedding must contain only finite numbers".to_string());
    }
    Ok(embedding)
}

pub async fn search_project_inner(
    project_path: String,
    query: String,
    top_k: usize,
    include_content: bool,
    query_embedding: Option<Vec<f32>>,
    as_of: Option<String>,
) -> Result<ProjectSearchResponse, String> {
    if query.trim().is_empty() {
        return Err("query is required".to_string());
    }
    let limit = top_k.clamp(1, MAX_RESULTS);
    let mut vectors = match query_embedding.filter(|v| !v.is_empty()) {
        Some(embedding) => search_by_embedding(&project_path, embedding, limit.max(10))
            .await
            .unwrap_or_else(|_| {
                eprintln!("[Search] vector search failed; using keyword results");
                vec![]
            }),
        None => vec![],
    };
    let (mut results, token_rank, vectors) = tokio::task::spawn_blocking(move || {
        let (results, ranks) = index::search_fts(
            &project_path,
            &query,
            limit,
            include_content,
            as_of.as_deref(),
            &mut vectors,
        )
        .map_err(|e| format!("Search index error: {e}"))?;
        Ok::<_, String>((results, ranks, vectors))
    })
    .await
    .map_err(|e| e.to_string())??;
    let vector_hits = vectors.len();
    let mut vector_rank = BTreeMap::new();
    let mut vector_score = BTreeMap::new();
    for (idx, vr) in vectors.iter().enumerate() {
        vector_rank.insert(vr.id.clone(), idx + 1);
        vector_score.insert(vr.id.clone(), vr.score);
    }

    if vector_hits == 0 {
        results.sort_by(|a, b| {
            b.score
                .partial_cmp(&a.score)
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| a.path.cmp(&b.path))
        });
        results.truncate(limit);
        return Ok(ProjectSearchResponse {
            mode: "keyword".to_string(),
            token_hits: token_rank.len(),
            vector_hits,
            results,
        });
    }

    apply_rrf_scores(&mut results, &token_rank, &vector_rank, &vector_score);

    results.sort_by(|a, b| {
        b.score
            .partial_cmp(&a.score)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a.path.cmp(&b.path))
    });
    results.truncate(limit);

    Ok(ProjectSearchResponse {
        mode: search_mode(token_rank.is_empty(), vector_hits).to_string(),
        token_hits: token_rank.len(),
        vector_hits,
        results,
    })
}

fn apply_rrf_scores(
    results: &mut [ProjectSearchResult],
    token_rank: &BTreeMap<String, usize>,
    vector_rank: &BTreeMap<String, usize>,
    vector_score: &BTreeMap<String, f32>,
) {
    for result in results {
        let rel = normalize_path(&result.path);
        let stem = file_stem(&result.path);
        let token = token_rank.get(&rel).copied();
        // Prefer canonical project-relative path key; fall back to legacy stem key
        // only when no canonical entry exists.
        let vector = vector_rank
            .get(&rel)
            .or_else(|| vector_rank.get(&stem))
            .copied();
        let mut rrf = 0.0;
        if let Some(rank) = token {
            rrf += 1.0 / (RRF_K + rank as f64);
        }
        if let Some(rank) = vector {
            rrf += 1.0 / (RRF_K + rank as f64);
        }
        if let Some(score) = vector_score
            .get(&rel)
            .or_else(|| vector_score.get(&stem))
            .copied()
        {
            result.vector_score = Some(score);
        }
        result.score = rrf;
    }
}

fn search_mode(token_rank_empty: bool, vector_hits: usize) -> &'static str {
    if vector_hits == 0 {
        "keyword"
    } else if token_rank_empty {
        "vector"
    } else {
        "hybrid"
    }
}

#[derive(Debug, Clone)]
struct PageVectorResult {
    id: String,
    score: f32,
    chunk_text: String,
    heading_path: String,
}

async fn search_by_embedding(
    project_path: &str,
    query_embedding: Vec<f32>,
    top_k: usize,
) -> Result<Vec<PageVectorResult>, String> {
    let raw_chunks = vectorstore::vector_search_chunks(
        project_path.to_string(),
        query_embedding,
        (top_k * 3).max(30),
    )
    .await?;
    if raw_chunks.is_empty() {
        return Ok(vec![]);
    }

    let mut by_page: BTreeMap<String, Vec<vectorstore::ChunkSearchResult>> = BTreeMap::new();
    for chunk in raw_chunks {
        by_page
            .entry(chunk.page_id.clone())
            .or_default()
            .push(chunk);
    }

    let mut ranked = Vec::new();
    for (id, mut chunks) in by_page {
        chunks.sort_by(|a, b| {
            b.score
                .partial_cmp(&a.score)
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| a.chunk_index.cmp(&b.chunk_index))
        });
        let top_chunk = chunks[0].clone();
        let top = top_chunk.score;
        let tail: f32 = chunks.iter().skip(1).map(|chunk| chunk.score).sum();
        let blended = top + (tail * 0.3).min((1.0 - top).max(0.0));
        ranked.push(PageVectorResult {
            id,
            score: blended,
            chunk_text: top_chunk.chunk_text,
            heading_path: top_chunk.heading_path,
        });
    }
    ranked.sort_by(|a, b| {
        b.score
            .partial_cmp(&a.score)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| a.id.cmp(&b.id))
    });
    ranked.truncate(top_k);
    Ok(ranked)
}

fn build_vector_snippet(result: &PageVectorResult) -> String {
    let mut text = result.chunk_text.trim().replace('\n', " ");
    if text.is_empty() {
        return String::new();
    }
    if text.chars().count() > SNIPPET_CONTEXT * 2 {
        text = text.chars().take(SNIPPET_CONTEXT * 2).collect::<String>();
        text.push_str("...");
    }
    let heading = result.heading_path.trim();
    if heading.is_empty() {
        text
    } else {
        format!("{heading}: {text}")
    }
}

const KOREAN_PARTICLES: &[&str] = &[
    "에서는",
    "에서도",
    "에서의",
    "으로는",
    "으로도",
    "에게서",
    "한테서",
    "부터는",
    "까지는",
    "보다는",
    "처럼은",
    "이라고는",
    "이라고",
    "인가요",
    "입니까",
    "에서",
    "에게",
    "한테",
    "으로",
    "까지",
    "부터",
    "보다",
    "처럼",
    "같이",
    "하고",
    "이나",
    "이며",
    "인가",
    "은",
    "는",
    "이",
    "가",
    "을",
    "를",
    "의",
    "에",
    "로",
    "와",
    "과",
    "도",
    "만",
];

fn is_hangul(c: char) -> bool {
    ('\u{ac00}'..='\u{d7af}').contains(&c)
}

fn strip_korean_particle(token: &str) -> String {
    for suffix in KOREAN_PARTICLES {
        if let Some(stem) = token.strip_suffix(suffix) {
            if stem.chars().count() >= 2 && stem.chars().any(is_hangul) {
                return stem.to_string();
            }
        }
    }
    token.to_string()
}

pub fn tokenize_query(query: &str) -> Vec<String> {
    let raw = query
        .to_lowercase()
        .split(is_query_separator)
        .filter(|token| token.chars().count() > 1)
        .filter(|token| !is_stop_word(token))
        .map(ToOwned::to_owned)
        .collect::<Vec<_>>();

    let mut out = Vec::new();
    for token in raw {
        let chars = token.chars().collect::<Vec<_>>();
        let has_han = chars.iter().any(|c| ('\u{3400}'..='\u{9fff}').contains(c));
        let has_hangul = chars.iter().any(|&c| is_hangul(c));

        if has_han && chars.len() > 2 {
            for pair in chars.windows(2) {
                out.push(pair.iter().collect());
            }
            for ch in &chars {
                let s = ch.to_string();
                if !is_stop_word(&s) {
                    out.push(s);
                }
            }
            out.push(token);
        } else if has_hangul {
            let stem = strip_korean_particle(&token);
            if is_stop_word(&stem) {
                continue;
            }
            let stem_chars = stem.chars().collect::<Vec<_>>();
            out.push(stem.clone());
            if stem != token {
                out.push(token);
            }
            if stem_chars.len() >= 3 {
                for pair in stem_chars.windows(2) {
                    let bigram: String = pair.iter().collect();
                    if !is_stop_word(&bigram) {
                        out.push(bigram);
                    }
                }
            }
        } else {
            out.push(token);
        }
    }
    out.into_iter()
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect()
}

fn is_query_separator(c: char) -> bool {
    c.is_whitespace()
        || c.is_ascii_punctuation()
        || matches!(
            c,
            '，' | '。'
                | '！'
                | '？'
                | '、'
                | '；'
                | '：'
                | '“'
                | '”'
                | '‘'
                | '’'
                | '（'
                | '）'
                | '·'
                | '～'
                | '…'
        )
}

fn is_stop_word(token: &str) -> bool {
    matches!(
        token,
        "的" | "是"
            | "了"
            | "什么"
            | "在"
            | "有"
            | "和"
            | "与"
            | "对"
            | "从"
            | "the"
            | "is"
            | "a"
            | "an"
            | "what"
            | "how"
            | "are"
            | "was"
            | "were"
            | "do"
            | "does"
            | "did"
            | "be"
            | "been"
            | "being"
            | "have"
            | "has"
            | "had"
            | "it"
            | "its"
            | "in"
            | "on"
            | "at"
            | "to"
            | "for"
            | "of"
            | "with"
            | "by"
            | "this"
            | "that"
            | "these"
            | "those"
            | "무엇"
            | "어떻게"
            | "어떤"
            | "어디"
            | "언제"
            | "얼마"
            | "인가"
            | "인가요"
            | "있나요"
            | "입니까"
            | "하는"
            | "되는"
            | "대한"
            | "관한"
            | "통해"
            | "위해"
            | "경우"
            | "때문"
            | "정도"
            | "그리고"
            | "하지만"
            | "그러나"
            | "또는"
            | "곳인가"
    )
}

fn trim_query_punctuation(value: &str) -> String {
    value.trim_matches(is_query_separator).to_string()
}

fn token_match_score(text: &str, tokens: &[String]) -> usize {
    let lower = text.to_lowercase();
    tokens
        .iter()
        .filter(|token| lower.contains(token.as_str()))
        .count()
}

pub fn extract_title(content: &str, file_name: &str) -> String {
    let has_frontmatter = content.starts_with("---");
    let mut in_frontmatter = has_frontmatter;
    let mut frontmatter_closed = false;
    for line in content.lines().skip(if has_frontmatter { 1 } else { 0 }) {
        let trimmed = line.trim();
        if in_frontmatter && trimmed == "---" {
            in_frontmatter = false;
            frontmatter_closed = true;
            continue;
        }
        if in_frontmatter && trimmed.starts_with("title:") {
            return trimmed
                .trim_start_matches("title:")
                .trim()
                .trim_matches('"')
                .trim_matches('\'')
                .to_string();
        }
        if has_frontmatter && !frontmatter_closed {
            continue;
        }
        if let Some(title) = trimmed.strip_prefix("# ") {
            return title.trim().to_string();
        }
    }
    file_name.trim_end_matches(".md").replace('-', " ")
}

pub fn extract_image_refs(content: &str) -> Vec<SearchImageRef> {
    let mut out = Vec::new();
    let mut seen = BTreeSet::new();
    let mut rest = content;
    while let Some(start) = rest.find("![") {
        rest = &rest[start + 2..];
        let Some(alt_end) = rest.find("](") else {
            break;
        };
        let alt = &rest[..alt_end];
        rest = &rest[alt_end + 2..];
        let Some(url_end) = rest.find(')') else {
            break;
        };
        let url = &rest[..url_end];
        if !url.trim().is_empty()
            && !url.contains(char::is_whitespace)
            && seen.insert(url.to_string())
        {
            out.push(SearchImageRef {
                url: url.to_string(),
                alt: alt.to_string(),
            });
        }
        rest = &rest[url_end + 1..];
    }
    out
}

async fn fetch_embedding(text: &str, cfg: &SearchEmbeddingConfig) -> Result<Vec<f32>, String> {
    let is_google = is_google_embedding_config(cfg);
    let is_doubao_multimodal = is_doubao_multimodal_embedding_config(cfg);
    let endpoint = if is_google {
        google_embedding_endpoint(cfg)
    } else {
        volcengine_embedding_endpoint(cfg)
    };
    let mut req = reqwest::Client::builder()
        .timeout(std::time::Duration::from_secs(
            SEARCH_EMBEDDING_TIMEOUT_SECS,
        ))
        .build()
        .map_err(|e| format!("Embedding HTTP client error: {e}"))?
        .post(endpoint)
        .header("Content-Type", "application/json");
    if !cfg.api_key.trim().is_empty() {
        if is_google {
            req = req.header("x-goog-api-key", cfg.api_key.trim());
        } else {
            req = req.bearer_auth(cfg.api_key.trim());
        }
    }
    if let Some(extra) = cfg.extra_headers.as_ref() {
        for (name, value) in extra {
            let trimmed = name.trim();
            let value = value.trim();
            if trimmed.is_empty() || value.is_empty() || !is_safe_extra_header_name(trimmed) {
                continue;
            }
            if is_reserved_extra_header_name(trimmed) {
                continue;
            }
            req = req.header(trimmed, value);
        }
    }
    let body = if is_google {
        google_embedding_body(&cfg.model, text, cfg.output_dimensionality)
    } else if is_doubao_multimodal {
        doubao_multimodal_embedding_body(&cfg.model, text)
    } else {
        json!({ "model": cfg.model, "input": text })
    };
    let resp = req
        .json(&body)
        .send()
        .await
        .map_err(|e| format!("Embedding request failed: {e}"))?;
    let status = resp.status();
    let data: Value = resp
        .json()
        .await
        .map_err(|e| format!("Embedding response parse failed: {e}"))?;
    if !status.is_success() {
        return Err(format!(
            "Embedding API HTTP {status}: {}",
            data.to_string().chars().take(200).collect::<String>()
        ));
    }
    parse_embedding_values(&data, is_google, is_doubao_multimodal)
}

fn parse_embedding_values(
    data: &Value,
    is_google: bool,
    is_doubao_multimodal: bool,
) -> Result<Vec<f32>, String> {
    let values = if is_google {
        data.get("embedding")
            .and_then(|v| v.get("values"))
            .and_then(Value::as_array)
    } else if is_doubao_multimodal {
        data.get("data")
            .and_then(|v| v.get("embedding"))
            .and_then(Value::as_array)
    } else {
        data.get("data")
            .and_then(Value::as_array)
            .and_then(|arr| arr.first())
            .and_then(|v| v.get("embedding"))
            .and_then(Value::as_array)
    }
    .ok_or_else(|| "Embedding response missing vector".to_string())?;
    let mut out = Vec::with_capacity(values.len());
    for value in values {
        let n = value
            .as_f64()
            .ok_or_else(|| "Embedding response contains non-number values".to_string())?;
        if !n.is_finite() {
            return Err("Embedding response contains non-finite values".to_string());
        }
        out.push(n as f32);
    }
    if out.is_empty() {
        return Err("Embedding response vector is empty".to_string());
    }
    Ok(out)
}

fn is_safe_extra_header_name(name: &str) -> bool {
    !name.is_empty()
        && name.bytes().all(|b| {
            matches!(
                b,
                b'!' | b'#'
                    | b'$'
                    | b'%'
                    | b'&'
                    | b'\''
                    | b'*'
                    | b'+'
                    | b'-'
                    | b'.'
                    | b'^'
                    | b'_'
                    | b'`'
                    | b'|'
                    | b'~'
                    | b'0'..=b'9'
                    | b'A'..=b'Z'
                    | b'a'..=b'z'
            )
        })
}

fn is_reserved_extra_header_name(name: &str) -> bool {
    matches!(
        name.trim().to_ascii_lowercase().as_str(),
        "authorization" | "content-type" | "host" | "content-length" | "x-goog-api-key"
    )
}

fn is_google_embedding_config(cfg: &SearchEmbeddingConfig) -> bool {
    let endpoint = cfg.endpoint.to_lowercase();
    endpoint.contains("generativelanguage.googleapis.com") || endpoint.contains(":embedcontent")
}

fn is_volcengine_embedding_endpoint(endpoint: &str) -> bool {
    let host = reqwest::Url::parse(endpoint)
        .ok()
        .and_then(|url| url.host_str().map(|host| host.to_lowercase()))
        .unwrap_or_else(|| {
            let trimmed = endpoint.trim();
            trimmed
                .split_once("://")
                .map(|(_, rest)| rest)
                .unwrap_or(trimmed)
                .split(['/', '?', '#'])
                .next()
                .unwrap_or("")
                .to_lowercase()
        });
    host == "volces.com" || host.ends_with(".volces.com") || host.contains("volcengine")
}

fn is_doubao_multimodal_embedding_config(cfg: &SearchEmbeddingConfig) -> bool {
    cfg.model
        .trim()
        .to_lowercase()
        .contains("doubao-embedding-vision")
}

fn volcengine_embedding_endpoint(cfg: &SearchEmbeddingConfig) -> String {
    let raw = cfg.endpoint.trim();
    if !is_volcengine_embedding_endpoint(raw) {
        return raw.to_string();
    }
    let suffix = if is_doubao_multimodal_embedding_config(cfg) {
        "/embeddings/multimodal"
    } else {
        "/embeddings"
    };
    append_endpoint_path(raw, suffix)
}

fn append_endpoint_path(endpoint: &str, target_suffix: &str) -> String {
    let suffix = target_suffix.trim_start_matches('/');
    match reqwest::Url::parse(endpoint) {
        Ok(mut url) => {
            let path = url.path().trim_end_matches('/').to_string();
            let lower_path = path.to_lowercase();
            let lower_suffix = format!("/{}", suffix.to_lowercase());
            if lower_path.ends_with(&lower_suffix) {
                url.set_path(if path.is_empty() { "/" } else { &path });
                return url.to_string();
            }
            if lower_path.ends_with("/embeddings/multimodal") && lower_suffix == "/embeddings" {
                let base = path.trim_end_matches("/multimodal");
                url.set_path(if base.is_empty() { "/" } else { base });
                return url.to_string();
            }
            if lower_path.ends_with("/embeddings") && lower_suffix == "/embeddings/multimodal" {
                url.set_path(&format!("{path}/multimodal"));
                return url.to_string();
            }
            let next = format!("{path}/{suffix}").replace("//", "/");
            url.set_path(&next);
            url.to_string()
        }
        Err(_) => {
            let (base, query) = endpoint.split_once('?').unwrap_or((endpoint, ""));
            let trimmed = base.trim_end_matches('/');
            let lower = trimmed.to_lowercase();
            let lower_suffix = format!("/{}", suffix.to_lowercase());
            let next = if lower.ends_with(&lower_suffix) {
                trimmed.to_string()
            } else if lower.ends_with("/embeddings/multimodal") && lower_suffix == "/embeddings" {
                trimmed.trim_end_matches("/multimodal").to_string()
            } else if lower.ends_with("/embeddings") && lower_suffix == "/embeddings/multimodal" {
                format!("{trimmed}/multimodal")
            } else {
                format!("{trimmed}/{suffix}")
            };
            if query.is_empty() {
                next
            } else {
                format!("{next}?{query}")
            }
        }
    }
}

fn google_embedding_endpoint(cfg: &SearchEmbeddingConfig) -> String {
    let raw = strip_google_api_key_query(cfg.endpoint.trim())
        .trim_end_matches('/')
        .to_string();
    if raw.to_lowercase().contains(":batchembedcontents") {
        return raw
            .replace(":batchEmbedContents", ":embedContent")
            .replace(":batchembedcontents", ":embedContent");
    }
    if raw.to_lowercase().contains(":embedcontent") {
        return raw;
    }
    let model = cfg.model.trim().trim_start_matches("models/");
    if raw.to_lowercase().contains("/models/") {
        format!("{raw}:embedContent")
    } else {
        format!("{raw}/models/{model}:embedContent")
    }
}

fn strip_google_api_key_query(endpoint: &str) -> String {
    if !endpoint.contains('?') {
        return endpoint.to_string();
    }
    match reqwest::Url::parse(endpoint) {
        Ok(mut url) => {
            let kept = url
                .query_pairs()
                .filter(|(key, _)| !key.eq_ignore_ascii_case("key"))
                .map(|(key, value)| (key.into_owned(), value.into_owned()))
                .collect::<Vec<_>>();
            url.query_pairs_mut().clear().extend_pairs(kept);
            url.to_string().trim_end_matches('?').to_string()
        }
        Err(_) => endpoint
            .split_once('?')
            .map(|(base, query)| {
                let kept = query
                    .split('&')
                    .filter(|pair| {
                        let key = pair.split_once('=').map(|(k, _)| k).unwrap_or(*pair);
                        !key.eq_ignore_ascii_case("key")
                    })
                    .collect::<Vec<_>>();
                if kept.is_empty() {
                    base.to_string()
                } else {
                    format!("{base}?{}", kept.join("&"))
                }
            })
            .unwrap_or_else(|| endpoint.to_string()),
    }
}

fn google_embedding_body(model: &str, text: &str, output_dimensionality: Option<u32>) -> Value {
    let model_path = if model.trim().starts_with("models/") {
        model.trim().to_string()
    } else {
        format!("models/{}", model.trim())
    };
    let mut body = json!({
        "model": model_path,
        "content": { "parts": [{ "text": text }] },
    });
    if let Some(dim) = output_dimensionality.filter(|dim| *dim > 0) {
        body["output_dimensionality"] = json!(dim);
    }
    body
}

fn doubao_multimodal_embedding_body(model: &str, text: &str) -> Value {
    json!({
        "model": model,
        "encoding_format": "float",
        "input": [{ "type": "text", "text": text }],
    })
}

pub fn build_snippet(content: &str, query: &str) -> String {
    let lower = content.to_lowercase();
    let q = query.to_lowercase();
    let idx = lower.find(&q).unwrap_or(0);
    let char_positions: Vec<usize> = content.char_indices().map(|(idx, _)| idx).collect();
    if char_positions.is_empty() {
        return String::new();
    }
    let match_char = char_positions
        .iter()
        .position(|byte| *byte >= idx)
        .unwrap_or(char_positions.len().saturating_sub(1));
    let query_chars = query.chars().count().max(1);
    let start_char = match_char.saturating_sub(SNIPPET_CONTEXT);
    let end_char = (match_char + query_chars + SNIPPET_CONTEXT).min(char_positions.len());
    let start = char_positions[start_char];
    let end = if end_char < char_positions.len() {
        char_positions[end_char]
    } else {
        content.len()
    };
    let mut snippet = content[start..end].replace('\n', " ");
    if start > 0 {
        snippet = format!("...{snippet}");
    }
    if end < content.len() {
        snippet.push_str("...");
    }
    snippet
}

fn normalize_path(path: &str) -> String {
    path.replace('\\', "/")
}

fn file_stem(path: &str) -> String {
    Path::new(path)
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("")
        .to_string()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicU64, Ordering};

    fn tmp_project() -> PathBuf {
        static COUNTER: AtomicU64 = AtomicU64::new(0);
        let id = COUNTER.fetch_add(1, Ordering::SeqCst);
        let path =
            std::env::temp_dir().join(format!("llm-wiki-search-test-{}-{id}", std::process::id()));
        let _ = fs::remove_dir_all(&path);
        fs::create_dir_all(path.join("wiki/concepts")).unwrap();
        path
    }

    fn write_page(root: &Path, rel: &str, content: &str) {
        let path = root.join(rel);
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(path, content).unwrap();
    }

    fn result(path: &str) -> ProjectSearchResult {
        ProjectSearchResult {
            path: path.to_string(),
            title: path.to_string(),
            snippet: String::new(),
            title_match: false,
            score: 0.0,
            vector_score: None,
            images: vec![],
            content: None,
            valid_from: None,
            valid_to: None,
            updated_at: None,
            supersedes: None,
        }
    }

    #[test]
    fn tokenizes_cjk_bigrams_and_chars() {
        let tokens = tokenize_query("默会知识");
        assert!(tokens.contains(&"默会".to_string()));
        assert!(tokens.contains(&"知识".to_string()));
        assert!(tokens.contains(&"默".to_string()));
    }

    #[test]
    fn extracts_image_refs_without_duplicates() {
        let refs = extract_image_refs("![a](wiki/media/x.png)\n![b](wiki/media/x.png)");
        assert_eq!(refs.len(), 1);
        assert_eq!(refs[0].alt, "a");
    }

    #[test]
    fn extract_title_uses_frontmatter_or_heading_not_body_title_lines() {
        let with_frontmatter = "---\ntitle: Real Title\n---\n\ntitle: Body Label\n# Heading";
        assert_eq!(
            extract_title(with_frontmatter, "fallback-name.md"),
            "Real Title"
        );

        let without_frontmatter = "intro\ntitle: Body Label\n# Real Heading";
        assert_eq!(
            extract_title(without_frontmatter, "fallback-name.md"),
            "Real Heading"
        );

        assert_eq!(
            extract_title("plain body", "vector-database.md"),
            "vector database"
        );
    }

    #[test]
    fn explicit_query_embedding_is_validated() {
        assert!(validate_query_embedding(vec![0.1, 0.2]).is_ok());
        assert!(validate_query_embedding(vec![]).is_err());
        assert!(validate_query_embedding(vec![f32::NAN]).is_err());
        assert!(validate_query_embedding(vec![f32::INFINITY]).is_err());
    }

    #[test]
    fn google_embedding_endpoint_strips_key_and_normalizes_batch_endpoint() {
        let cfg = SearchEmbeddingConfig {
            enabled: true,
            endpoint: "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-001:batchEmbedContents?key=URL_KEY&alt=json".to_string(),
            api_key: "HEADER_KEY".to_string(),
            model: "gemini-embedding-001".to_string(),
            output_dimensionality: Some(768),
            extra_headers: None,
        };

        let endpoint = google_embedding_endpoint(&cfg);
        assert!(endpoint.contains(":embedContent"));
        assert!(!endpoint.contains(":batchEmbedContents"));
        assert!(!endpoint.contains("URL_KEY"));
        assert!(endpoint.contains("alt=json"));

        let body = google_embedding_body("gemini-embedding-001", "hello", Some(768));
        assert_eq!(body["model"], "models/gemini-embedding-001");
        assert_eq!(body["output_dimensionality"], 768);
    }

    #[test]
    fn volcengine_embedding_endpoint_only_appends_for_volcengine_hosts() {
        let cfg = SearchEmbeddingConfig {
            enabled: true,
            endpoint: "https://ark.cn-beijing.volces.com/api/v3".to_string(),
            api_key: "ARK_KEY".to_string(),
            model: "doubao-embedding-text-240715".to_string(),
            output_dimensionality: None,
            extra_headers: None,
        };
        assert_eq!(
            volcengine_embedding_endpoint(&cfg),
            "https://ark.cn-beijing.volces.com/api/v3/embeddings"
        );

        let custom = SearchEmbeddingConfig {
            endpoint: "https://gateway.example.com/proxy/volcengine?upstream=volces.com"
                .to_string(),
            ..cfg.clone()
        };
        assert_eq!(
            volcengine_embedding_endpoint(&custom),
            "https://gateway.example.com/proxy/volcengine?upstream=volces.com"
        );
    }

    #[test]
    fn doubao_multimodal_endpoint_and_body_use_vision_shape() {
        let cfg = SearchEmbeddingConfig {
            enabled: true,
            endpoint: "https://ark.cn-beijing.volces.com/api/v3/embeddings?trace=1".to_string(),
            api_key: "ARK_KEY".to_string(),
            model: "doubao-embedding-vision".to_string(),
            output_dimensionality: None,
            extra_headers: None,
        };

        assert_eq!(
            volcengine_embedding_endpoint(&cfg),
            "https://ark.cn-beijing.volces.com/api/v3/embeddings/multimodal?trace=1"
        );

        let body = doubao_multimodal_embedding_body("doubao-embedding-vision", "hello");
        assert_eq!(body["model"], "doubao-embedding-vision");
        assert_eq!(body["encoding_format"], "float");
        assert_eq!(body["input"][0]["type"], "text");
        assert_eq!(body["input"][0]["text"], "hello");
    }

    #[test]
    fn volcengine_embedding_endpoint_does_not_duplicate_existing_suffixes() {
        let cfg = SearchEmbeddingConfig {
            enabled: true,
            endpoint: "https://ARK.cn-beijing.volces.com/api/v3/embeddings".to_string(),
            api_key: "ARK_KEY".to_string(),
            model: "doubao-embedding-text-240715".to_string(),
            output_dimensionality: None,
            extra_headers: None,
        };
        assert_eq!(
            volcengine_embedding_endpoint(&cfg),
            "https://ark.cn-beijing.volces.com/api/v3/embeddings"
        );

        let vision = SearchEmbeddingConfig {
            endpoint: "https://ark.cn-beijing.volces.com/api/v3/embeddings/multimodal".to_string(),
            model: "doubao-embedding-vision".to_string(),
            ..cfg.clone()
        };
        assert_eq!(
            volcengine_embedding_endpoint(&vision),
            "https://ark.cn-beijing.volces.com/api/v3/embeddings/multimodal"
        );

        let text_on_multimodal_endpoint = SearchEmbeddingConfig {
            model: "doubao-embedding-text-240715".to_string(),
            ..vision
        };
        assert_eq!(
            volcengine_embedding_endpoint(&text_on_multimodal_endpoint),
            "https://ark.cn-beijing.volces.com/api/v3/embeddings"
        );
    }

    #[test]
    fn doubao_multimodal_detection_is_model_driven_for_custom_gateways() {
        let cfg = SearchEmbeddingConfig {
            enabled: true,
            endpoint: "https://gateway.example.com/ark/embeddings/multimodal".to_string(),
            api_key: "KEY".to_string(),
            model: "doubao-embedding-vision".to_string(),
            output_dimensionality: None,
            extra_headers: None,
        };

        assert!(is_doubao_multimodal_embedding_config(&cfg));
        assert_eq!(
            volcengine_embedding_endpoint(&cfg),
            "https://gateway.example.com/ark/embeddings/multimodal"
        );

        let body = doubao_multimodal_embedding_body(&cfg.model, "hello");
        assert_eq!(body["input"][0]["type"], "text");
        assert_eq!(body["input"][0]["text"], "hello");
    }

    #[test]
    fn doubao_multimodal_response_shape_is_distinct_from_openai_shape() {
        let values =
            parse_embedding_values(&json!({ "data": { "embedding": [0.1, 0.2] } }), false, true)
                .expect("vision response should parse");
        assert_eq!(values, vec![0.1, 0.2]);

        assert!(
            parse_embedding_values(&json!({ "data": [{ "embedding": [0.1] }] }), false, true,)
                .is_err()
        );
    }

    #[test]
    fn extra_embedding_header_names_are_validated_and_reserved_names_are_skipped() {
        assert!(is_safe_extra_header_name("X-Model-Provider-Id"));
        assert!(is_safe_extra_header_name("x_trace.id"));
        assert!(!is_safe_extra_header_name(""));
        assert!(!is_safe_extra_header_name("Bad Header"));
        assert!(!is_safe_extra_header_name("中文"));

        assert!(is_reserved_extra_header_name("Authorization"));
        assert!(is_reserved_extra_header_name("content-type"));
        assert!(is_reserved_extra_header_name("X-Goog-Api-Key"));
        assert!(!is_reserved_extra_header_name("X-Model-Provider-Id"));
    }

    #[test]
    fn rrf_combines_token_and_vector_ranks_and_keeps_vector_score() {
        let mut results = vec![
            result("wiki/concepts/both.md"),
            result("wiki/concepts/token-only.md"),
            result("wiki/concepts/vector-only.md"),
        ];
        let token_rank = BTreeMap::from([
            ("wiki/concepts/both.md".to_string(), 1),
            ("wiki/concepts/token-only.md".to_string(), 2),
        ]);
        let vector_rank = BTreeMap::from([("both".to_string(), 1), ("vector-only".to_string(), 2)]);
        let vector_score =
            BTreeMap::from([("both".to_string(), 0.95), ("vector-only".to_string(), 0.8)]);

        apply_rrf_scores(&mut results, &token_rank, &vector_rank, &vector_score);
        results.sort_by(|a, b| b.score.partial_cmp(&a.score).unwrap());

        assert_eq!(results[0].path, "wiki/concepts/both.md");
        assert!((results[0].score - (1.0 / 61.0 + 1.0 / 61.0)).abs() < 0.000001);
        assert_eq!(results[0].vector_score, Some(0.95));
        assert!((results[1].score - (1.0 / 62.0)).abs() < 0.000001);
        assert!((results[2].score - (1.0 / 62.0)).abs() < 0.000001);
    }

    #[test]
    fn search_mode_distinguishes_keyword_vector_and_hybrid() {
        assert_eq!(search_mode(false, 0), "keyword");
        assert_eq!(search_mode(true, 3), "vector");
        assert_eq!(search_mode(false, 3), "hybrid");
    }

    #[test]
    fn vector_only_materialization_uses_chunk_snippet_and_any_wiki_subdir() {
        let root = tmp_project();
        write_page(
            &root,
            "wiki/custom/deep-page.md",
            "---\ntitle: Deep Page\n---\n\n# Deep Page\n\nThe literal query is absent here.",
        );
        let mut vector_results = vec![PageVectorResult {
            id: "deep-page".to_string(),
            score: 0.91,
            chunk_text: "A semantic chunk explains the actual reason for retrieval.".to_string(),
            heading_path: "Section > Detail".to_string(),
        }];
        let (results, _) = index::search_fts(
            &root.to_string_lossy(),
            "unrelated",
            10,
            false,
            None,
            &mut vector_results,
        )
        .unwrap();

        assert_eq!(results.len(), 1);
        assert_eq!(results[0].path, "wiki/custom/deep-page.md");
        assert_eq!(results[0].title, "Deep Page");
        assert_eq!(results[0].vector_score, Some(0.91));
        assert!(results[0].snippet.contains("Section > Detail"));
        assert!(results[0].snippet.contains("semantic chunk"));
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn vector_snippet_empty_chunk_does_not_echo_query() {
        let vector = PageVectorResult {
            id: "empty".to_string(),
            score: 0.5,
            chunk_text: "  ".to_string(),
            heading_path: "Heading".to_string(),
        };

        assert_eq!(build_vector_snippet(&vector), "");
    }

    #[tokio::test]
    async fn keyword_search_prefers_filename_exact_match() {
        let root = tmp_project();
        write_page(
            &root,
            "wiki/concepts/attention.md",
            "---\ntitle: Attention\n---\n\n# Attention\n\nbody about attention.",
        );
        write_page(
            &root,
            "wiki/concepts/random.md",
            "---\ntitle: Random\n---\n\n# Random\n\nattention is mentioned briefly.",
        );

        let out = search_project_inner(
            root.to_string_lossy().to_string(),
            "attention".into(),
            20,
            false,
            None,
            None,
        )
        .await
        .unwrap();

        assert_eq!(out.mode, "keyword");
        assert_eq!(out.results[0].title, "Attention");
        assert!(out.results[0].title_match);
        assert!(out.results[0].score > 100.0);
        let _ = fs::remove_dir_all(root);
    }

    #[tokio::test]
    async fn keyword_search_handles_cjk_bigram_queries() {
        let root = tmp_project();
        write_page(
            &root,
            "wiki/concepts/tacit.md",
            "---\ntitle: 默会知识\n---\n\n# 默会知识\n\n默会知识强调难以言明的实践经验。",
        );

        let out = search_project_inner(
            root.to_string_lossy().to_string(),
            "默会知识".into(),
            20,
            false,
            None,
            None,
        )
        .await
        .unwrap();

        assert_eq!(out.results[0].title, "默会知识");
        assert!(out.results[0].snippet.contains("默会知识"));
        let _ = fs::remove_dir_all(root);
    }

    #[tokio::test]
    async fn keyword_search_phrase_in_content_beats_scattered_tokens() {
        let root = tmp_project();
        write_page(
            &root,
            "wiki/concepts/phrase.md",
            "---\ntitle: Phrase\n---\n\n# Phrase\n\nThe phrase vector database appears together.",
        );
        write_page(
            &root,
            "wiki/concepts/scattered.md",
            "---\ntitle: Scattered\n---\n\n# Scattered\n\nvector appears here. database appears later.",
        );

        let out = search_project_inner(
            root.to_string_lossy().to_string(),
            "vector database".into(),
            20,
            false,
            None,
            None,
        )
        .await
        .unwrap();

        assert_eq!(out.results[0].title, "Phrase");
        let _ = fs::remove_dir_all(root);
    }

    #[tokio::test]
    async fn conflicting_pages_are_not_ranked_by_frontmatter_date() {
        let root = tmp_project();
        write_page(
            &root,
            "wiki/entities/a-old.md",
            "---\ntype: entity\ntitle: 기존 기록\ncreated: 2025-01-01\nupdated: 2025-01-01\n---\n\nA 도매상은 5곳이다.",
        );
        write_page(
            &root,
            "wiki/queries/z-new.md",
            "---\ntype: query\ntitle: 최신 기록\ncreated: 2026-07-20\nupdated: 2026-07-20\n---\n\nA 도매상은 4곳이다. 최신 정보다.",
        );

        let out = search_project_inner(
            root.to_string_lossy().to_string(),
            "A 도매상은 몇 곳인가".into(),
            20,
            true,
            None,
            None,
        )
        .await
        .unwrap();

        assert_eq!(out.results.len(), 2);
        assert_eq!(out.results[0].path, "wiki/entities/a-old.md");
        assert_eq!(out.results[1].path, "wiki/queries/z-new.md");
        assert!(out.results[0]
            .content
            .as_deref()
            .unwrap()
            .contains("updated: 2025-01-01"));
        assert!(out.results[1]
            .content
            .as_deref()
            .unwrap()
            .contains("updated: 2026-07-20"));
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn tokenizes_hangul_bigrams_and_strips_particles() {
        let tokens = tokenize_query("포켓도어의 수리방법을 어떻게 확인하나요?");
        assert!(tokens.contains(&"포켓도어".to_string()));
        assert!(tokens.contains(&"포켓".to_string()));
        assert!(tokens.contains(&"도어".to_string()));
        assert!(tokens.contains(&"수리방법".to_string()));
        assert!(tokens.contains(&"수리".to_string()));
        assert!(tokens.contains(&"방법".to_string()));
        assert!(!tokens.contains(&"어떻게".to_string()));
        assert!(!tokens.contains(&"포".to_string()));
    }

    #[tokio::test]
    async fn keyword_search_matches_korean_particle_inflections() {
        let root = tmp_project();
        write_page(
            &root,
            "wiki/concepts/pocket-door.md",
            "---\ntitle: 포켓도어 점검 접근\n---\n\n# 포켓도어 점검 접근\n\n포켓도어 레일 수리 시 상부 점검구가 필요하다.",
        );

        let out = search_project_inner(
            root.to_string_lossy().to_string(),
            "포켓도어의 레일을 수리하는 방법".into(),
            20,
            false,
            None,
            None,
        )
        .await
        .unwrap();

        assert_eq!(out.results.len(), 1);
        assert_eq!(out.results[0].title, "포켓도어 점검 접근");
        let _ = fs::remove_dir_all(root);
    }

    #[test]
    fn incremental_fts_sync_and_rollback() {
        let root = tmp_project();
        let project = root.to_str().unwrap();
        let mut db = rusqlite::Connection::open_in_memory().unwrap();
        db.execute_batch(include_str!("search/schema.sql")).unwrap();
        write_page(&root, "wiki/a.md", "# before");
        write_page(&root, "wiki/b.md", "# unchanged");
        assert_eq!(index::sync_fts_index(&mut db, project).unwrap(), 2);
        assert_eq!(index::sync_fts_index(&mut db, project).unwrap(), 0);
        write_page(&root, "wiki/a.md", "# after edit");
        fs::remove_file(root.join("wiki/b.md")).unwrap();
        fs::write(root.join("wiki/bad.md"), [0xff]).unwrap();
        assert!(index::sync_fts_index(&mut db, project).is_err());
        let hits = |q: &str, db: &rusqlite::Connection| {
            db.query_row(
                "SELECT count(*) FROM docs_fts WHERE docs_fts MATCH ?",
                [q],
                |row| row.get::<_, usize>(0),
            )
            .unwrap()
        };
        assert_eq!(hits("before OR unchanged", &db), 2);
        fs::remove_file(root.join("wiki/bad.md")).unwrap();
        assert_eq!(index::sync_fts_index(&mut db, project).unwrap(), 1);
        assert_eq!(hits("before OR unchanged", &db), 0);
        assert_eq!(hits("after", &db), 1);
        fs::remove_dir_all(root).unwrap();
    }

    #[tokio::test]
    async fn fts_handles_literals_duplicate_stems_and_rebuild() {
        let root = tmp_project();
        let project = root.to_string_lossy().into_owned();
        write_page(&root, "wiki/a/same.md", "# 포켓도어의 레일");
        write_page(&root, "wiki/b/same.md", "# 포켓도어를 확인");
        let mut vectors = vec![PageVectorResult {
            id: "same".into(),
            score: 0.9,
            chunk_text: "ambiguous".into(),
            heading_path: String::new(),
        }];
        let (results, ranks) =
            index::search_fts(&project, "포켓도어", 1, false, None, &mut vectors).unwrap();
        assert_eq!(ranks.len(), 2);
        assert!(vectors.is_empty());
        assert_eq!(results.len(), 1);
        assert!(results[0].content.is_none());
        fs::remove_file(root.join(".llm-wiki/search-fts.sqlite")).unwrap();
        let out = search_project_inner(
            project.clone(),
            "\"포켓도어\" OR (NOT *".into(),
            10,
            true,
            None,
            None,
        )
        .await
        .unwrap();
        assert_eq!(out.results.len(), 2);
        assert!(out.results[0].content.is_some());
        let out = search_project_inner(project, "*()".into(), 10, false, None, None)
            .await
            .unwrap();
        assert!(out.results.is_empty());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn rrf_prefers_canonical_rel_path_over_legacy_stem() {
        let mut results = vec![
            result("wiki/doors/spec.md"),
            result("wiki/gypsum/spec.md"),
        ];
        let token_rank = BTreeMap::from([
            ("wiki/doors/spec.md".to_string(), 1),
            ("wiki/gypsum/spec.md".to_string(), 2),
        ]);
        let vector_rank = BTreeMap::from([
            ("wiki/gypsum/spec.md".to_string(), 1),
            ("wiki/doors/spec.md".to_string(), 3),
        ]);
        let vector_score = BTreeMap::from([
            ("wiki/gypsum/spec.md".to_string(), 0.96),
            ("wiki/doors/spec.md".to_string(), 0.40),
        ]);

        apply_rrf_scores(&mut results, &token_rank, &vector_rank, &vector_score);
        assert_eq!(results[0].vector_score, Some(0.40));
        assert_eq!(results[1].vector_score, Some(0.96));
    }

    #[test]
    fn duplicate_stems_with_canonical_vector_ids_resolve_independently() {
        let root = tmp_project();
        let project = root.to_string_lossy().into_owned();
        write_page(&root, "wiki/doors/spec.md", "# 도어 규격\n\nABS 도어 규격");
        write_page(&root, "wiki/gypsum/spec.md", "# 석고보드 규격\n\n방화 석고보드 규격");
        let mut vectors = vec![
            PageVectorResult {
                id: "wiki/gypsum/spec.md".into(),
                score: 0.94,
                chunk_text: "방화 석고보드 12.5mm 규격".into(),
                heading_path: "규격".into(),
            },
            PageVectorResult {
                id: "spec".into(),
                score: 0.50,
                chunk_text: "ambiguous legacy stem".into(),
                heading_path: String::new(),
            },
        ];
        let (results, _) =
            index::search_fts(&project, "없는단어", 10, false, None, &mut vectors).unwrap();
        assert_eq!(vectors.len(), 1);
        assert_eq!(vectors[0].id, "wiki/gypsum/spec.md");
        assert_eq!(results.len(), 1);
        assert_eq!(results[0].path, "wiki/gypsum/spec.md");
        fs::remove_dir_all(root).unwrap();
    }

    #[tokio::test]
    async fn bitemporal_as_of_distinguishes_old_and_new_prices() {
        let root = tmp_project();
        let project = root.to_string_lossy().into_owned();
        write_page(
            &root,
            "wiki/pricing/gypsum-2025.md",
            "---\ntitle: 2025 석고보드 단가표\nvalid_from: 2025-01-01\nvalid_to: 2025-12-31\nupdated_at: 2025-01-10\n---\n\n일반 석고보드 9.5mm 단가는 3,900원이다.",
        );
        write_page(
            &root,
            "wiki/pricing/gypsum-2026.md",
            "---\ntitle: 2026 석고보드 단가표\nvalid_from: 2026-01-01\nupdated_at: 2026-01-05\nsupersedes: wiki/pricing/gypsum-2025.md\n---\n\n일반 석고보드 9.5mm 단가는 4,400원이다.",
        );

        let current = search_project_inner(
            project.clone(),
            "석고보드 단가".into(),
            10,
            false,
            None,
            Some("2026-06-01".into()),
        )
        .await
        .unwrap();
        assert_eq!(current.results.len(), 1);
        assert_eq!(current.results[0].path, "wiki/pricing/gypsum-2026.md");
        assert_eq!(
            current.results[0].supersedes.as_deref(),
            Some("wiki/pricing/gypsum-2025.md")
        );

        let past = search_project_inner(
            project,
            "석고보드 단가".into(),
            10,
            false,
            None,
            Some("2025-06-01".into()),
        )
        .await
        .unwrap();
        assert_eq!(past.results.len(), 1);
        assert_eq!(past.results[0].path, "wiki/pricing/gypsum-2025.md");
        fs::remove_dir_all(root).unwrap();
    }

    #[tokio::test]
    async fn bitemporal_rejects_inverted_validity_and_handles_cyclic_supersedes() {
        let root = tmp_project();
        let project = root.to_string_lossy().into_owned();
        write_page(
            &root,
            "wiki/rules/inverted.md",
            "---\ntitle: 잘못된 유효기간\nvalid_from: 2026-12-01\nvalid_to: 2026-01-01\n---\n\n시공 기준 역전 테스트",
        );
        write_page(
            &root,
            "wiki/rules/cycle-a.md",
            "---\ntitle: 순환 A\nvalid_from: 2026-01-01\nsupersedes: wiki/rules/cycle-b.md\n---\n\n시공 기준 순환 A",
        );
        write_page(
            &root,
            "wiki/rules/cycle-b.md",
            "---\ntitle: 순환 B\nvalid_from: 2026-01-01\nsupersedes: wiki/rules/cycle-a.md\n---\n\n시공 기준 순환 B",
        );

        let out = search_project_inner(
            project,
            "시공 기준".into(),
            10,
            false,
            None,
            Some("2026-06-01".into()),
        )
        .await
        .unwrap();
        assert!(!out.results.iter().any(|r| r.path == "wiki/rules/inverted.md"));
        fs::remove_dir_all(root).unwrap();
    }

    #[tokio::test]
    async fn upgrades_legacy_p0_fts_db_without_supersedes_column_in_place() {
        let root = tmp_project();
        let project = root.to_string_lossy().into_owned();
        write_page(
            &root,
            "wiki/pricing/gypsum-old.md",
            "---\ntitle: 구단가\nvalid_from: 2024-01-01\nvalid_to: 2024-12-31\n---\n\n석고보드 구단가 3,500원",
        );
        write_page(
            &root,
            "wiki/pricing/gypsum-new.md",
            "---\ntitle: 신단가\nvalid_from: 2025-01-01\nsupersedes: wiki/pricing/gypsum-old.md\n---\n\n석고보드 신단가 4,200원",
        );

        let db_dir = root.join(".llm-wiki");
        fs::create_dir_all(&db_dir).unwrap();
        {
            let db = rusqlite::Connection::open(db_dir.join("search-fts.sqlite")).unwrap();
            db.execute_batch(
                "CREATE TABLE docs (
                    rel_path TEXT PRIMARY KEY,
                    stem TEXT NOT NULL,
                    title TEXT NOT NULL,
                    page_type TEXT NOT NULL DEFAULT '',
                    mtime_ns INTEGER NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    content_hash TEXT NOT NULL,
                    valid_from TEXT,
                    valid_to TEXT,
                    updated_at TEXT,
                    body TEXT NOT NULL,
                    terms_2gram TEXT NOT NULL
                );
                CREATE INDEX idx_docs_stem ON docs(stem);
                CREATE INDEX idx_docs_snapshot ON docs(rel_path, mtime_ns, size_bytes);
                CREATE VIRTUAL TABLE docs_fts USING fts5(
                    rel_path UNINDEXED, title, body, terms_2gram,
                    content='docs', content_rowid='rowid',
                    tokenize='unicode61 remove_diacritics 2'
                );",
            )
            .unwrap();
            db.execute(
                "INSERT INTO docs(rel_path,stem,title,page_type,mtime_ns,size_bytes,content_hash,body,terms_2gram)
                 VALUES('wiki/pricing/gypsum-old.md','gypsum-old','구단가','',1,10,'h','old','old')",
                [],
            )
            .unwrap();
        }

        let out = search_project_inner(
            project,
            "석고보드".into(),
            10,
            false,
            None,
            None,
        )
        .await
        .unwrap();
        assert_eq!(out.results.len(), 1);
        assert_eq!(out.results[0].path, "wiki/pricing/gypsum-new.md");
        assert_eq!(
            out.results[0].supersedes.as_deref(),
            Some("wiki/pricing/gypsum-old.md")
        );
        fs::remove_dir_all(root).unwrap();
    }

    #[tokio::test]
    async fn default_search_without_as_of_excludes_expired_and_superseded_docs() {
        let root = tmp_project();
        let project = root.to_string_lossy().into_owned();
        write_page(
            &root,
            "wiki/spec/expired.md",
            "---\ntitle: 만료 기준\nvalid_from: 2019-01-01\nvalid_to: 2020-12-31\n---\n\n방수석고 시공 기준 구버전",
        );
        write_page(
            &root,
            "wiki/spec/superseded.md",
            "---\ntitle: 대체된 기준\nvalid_from: 2021-01-01\n---\n\n방수석고 시공 기준 중간버전",
        );
        write_page(
            &root,
            "wiki/spec/active.md",
            "---\ntitle: 현행 기준\nvalid_from: 2022-01-01\nsupersedes: wiki/spec/superseded.md\n---\n\n방수석고 시공 기준 최신",
        );

        let default_out = search_project_inner(
            project.clone(),
            "방수석고 시공 기준".into(),
            10,
            false,
            None,
            None,
        )
        .await
        .unwrap();
        assert_eq!(default_out.results.len(), 1);
        assert_eq!(default_out.results[0].path, "wiki/spec/active.md");

        let past_out = search_project_inner(
            project.clone(),
            "방수석고 시공 기준".into(),
            10,
            false,
            None,
            Some("2020-06-01".into()),
        )
        .await
        .unwrap();
        assert_eq!(past_out.results.len(), 1);
        assert_eq!(past_out.results[0].path, "wiki/spec/expired.md");

        let all_out = search_project_inner(
            project,
            "방수석고 시공 기준".into(),
            10,
            false,
            None,
            Some("all".into()),
        )
        .await
        .unwrap();
        assert_eq!(all_out.results.len(), 3);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    #[ignore = "local 10000-page latency measurement"]
    fn fts_latency() {
        let root = tmp_project();
        for i in 0..10000 {
            let body = if i % 100 == 0 {
                "포켓도어를 수리"
            } else {
                "합판과 목재"
            };
            write_page(&root, &format!("wiki/concepts/p{i}.md"), body);
        }
        for _ in 0..6 {
            let start = std::time::Instant::now();
            let (_, ranks) =
                index::search_fts(root.to_str().unwrap(), "포켓도어의", 20, false, None, &mut vec![])
                    .unwrap();
            assert_eq!(ranks.len(), 100);
            eprintln!("FTS sync + search {:?}", start.elapsed());
        }
        fs::remove_dir_all(root).unwrap();
    }
}
