import { invoke } from "@tauri-apps/api/core"
import { normalizePath } from "@/lib/path-utils"
import { useWikiStore } from "@/stores/wiki-store"

export interface ImageRef {
  url: string
  alt: string
}

export interface SearchResult {
  path: string
  title: string
  snippet: string
  titleMatch: boolean
  score: number
  vectorScore?: number
  images: ImageRef[]
  validFrom?: string
  validTo?: string
  updatedAt?: string
  supersedes?: string
}

export interface SearchWikiOptions {
  topK?: number
  includeContent?: boolean
  asOf?: string
}

interface BackendSearchResponse {
  // Reserved for result badges/debug UI. The backend already returns these
  // signals so API and WebView search share the same retrieval contract.
  mode: "keyword" | "vector" | "hybrid"
  results: SearchResult[]
  tokenHits: number
  vectorHits: number
}

const STOP_WORDS = new Set([
  "的", "是", "了", "什么", "在", "有", "和", "与", "对", "从",
  "the", "is", "a", "an", "what", "how", "are", "was", "were",
  "do", "does", "did", "be", "been", "being", "have", "has", "had",
  "it", "its", "in", "on", "at", "to", "for", "of", "with", "by",
  "this", "that", "these", "those",
  // Korean function / interrogative stop words
  "무엇", "어떻게", "어떤", "어디", "언제", "얼마", "인가", "인가요",
  "있나요", "입니까", "하는", "되는", "대한", "관한", "통해", "위해",
  "경우", "때문", "정도", "그리고", "하지만", "그러나", "또는", "곳인가",
])

// Ordered longest-first so compound particles strip before single-char suffixes.
const KOREAN_PARTICLES = [
  "에서는", "에서도", "에서의", "으로는", "으로도", "에게서", "한테서",
  "부터는", "까지는", "보다는", "처럼은", "이라고", "이라고는",
  "인가요", "입니까", "에서", "에게", "한테", "으로", "까지", "부터", "보다", "처럼",
  "같이", "하고", "이나", "이며", "인가", "은", "는", "이", "가",
  "을", "를", "의", "에", "로", "와", "과", "도", "만",
]

function isHangul(ch: string): boolean {
  const code = ch.charCodeAt(0)
  return code >= 0xac00 && code <= 0xd7af
}

function stripKoreanParticle(token: string): string {
  for (const suffix of KOREAN_PARTICLES) {
    if (token.length > suffix.length && token.endsWith(suffix)) {
      const stem = token.slice(0, token.length - suffix.length)
      if ([...stem].length >= 2 && [...stem].some(isHangul)) {
        return stem
      }
    }
  }
  return token
}

export function tokenizeQuery(query: string): string[] {
  const rawTokens = query
    .toLowerCase()
    .split(/[\s,，。！？、；：""''（）()\-_/\\·~～…]+/)
    .filter((t) => t.length > 1)
    .filter((t) => !STOP_WORDS.has(t))

  const tokens: string[] = []
  for (const token of rawTokens) {
    const chars = [...token]
    const hasHan = chars.some((ch) => /[\u4e00-\u9fff\u3400-\u4dbf]/.test(ch))
    const hasHangul = chars.some(isHangul)

    if (hasHan && chars.length > 2) {
      for (let i = 0; i < chars.length - 1; i++) tokens.push(chars[i] + chars[i + 1])
      for (const ch of chars) {
        if (!STOP_WORDS.has(ch)) tokens.push(ch)
      }
      tokens.push(token)
    } else if (hasHangul) {
      const stem = stripKoreanParticle(token)
      if (STOP_WORDS.has(stem)) continue
      const stemChars = [...stem]
      tokens.push(stem)
      if (stem !== token) tokens.push(token)
      if (stemChars.length >= 3) {
        for (let i = 0; i < stemChars.length - 1; i++) {
          const pair = stemChars[i] + stemChars[i + 1]
          if (!STOP_WORDS.has(pair)) tokens.push(pair)
        }
      }
    } else {
      tokens.push(token)
    }
  }
  return [...new Set(tokens)]
}

export async function searchWiki(
  projectPath: string,
  query: string,
  options?: SearchWikiOptions,
): Promise<SearchResult[]> {
  if (!query.trim()) return []
  const pp = normalizePath(projectPath)
  const embCfg = useWikiStore.getState().embeddingConfig

  const payload: Record<string, unknown> = {
    projectPath: pp,
    query,
    topK: options?.topK ?? 20,
    includeContent: options?.includeContent ?? false,
    queryEmbedding: null,
    embeddingConfig: embCfg,
  }
  if (options?.asOf?.trim()) {
    payload.asOf = options.asOf.trim()
  }

  const response = await invoke<BackendSearchResponse>("search_project", payload)

  return response.results.map((result) => ({
    ...result,
    path: `${pp}/${normalizePath(result.path).replace(/^\/+/, "")}`,
  }))
}
