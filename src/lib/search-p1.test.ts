import { describe, it, expect, vi, beforeEach } from "vitest"

const mockInvoke = vi.fn<(cmd: string, args?: unknown) => Promise<unknown>>()
vi.mock("@tauri-apps/api/core", () => ({
  invoke: (cmd: string, args?: unknown) => mockInvoke(cmd, args),
}))

const mockHttpFetch = vi.fn<(url: string, opts?: RequestInit) => Promise<Response>>()
vi.mock("@/lib/tauri-fetch", () => ({
  getHttpFetch: () => Promise.resolve(mockHttpFetch),
  isFetchNetworkError: () => false,
}))

const mockReadFile = vi.fn<(path: string) => Promise<string>>()
const mockListDirectory = vi.fn<(path: string) => Promise<unknown[]>>()
vi.mock("@/commands/fs", () => ({
  readFile: (path: string) => mockReadFile(path),
  listDirectory: (path: string) => mockListDirectory(path),
}))

import { useWikiStore } from "@/stores/wiki-store"
import { searchWiki } from "./search"
import { toCanonicalPageId, embedAllPages } from "./embedding"

const embedCfg = {
  enabled: true,
  endpoint: "http://localhost:1234/v1/embeddings",
  apiKey: "",
  model: "test-embed",
}

function okEmbeddingResponse(vec: number[] = [0.2, 0.8]): Response {
  return new Response(JSON.stringify({ data: [{ embedding: vec }] }), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  })
}

beforeEach(() => {
  mockInvoke.mockReset()
  mockHttpFetch.mockReset()
  mockReadFile.mockReset()
  mockListDirectory.mockReset()
})

describe("P1 document identifier normalization", () => {
  it("normalizes project-local paths to canonical relative POSIX page_id", () => {
    expect(toCanonicalPageId("/proj", "/proj/wiki/doors/spec.md")).toBe("wiki/doors/spec.md")
    expect(toCanonicalPageId("/proj/", "/proj/wiki/gypsum/spec.md")).toBe("wiki/gypsum/spec.md")
    expect(toCanonicalPageId("C:\\proj", "C:\\proj\\wiki\\doors\\spec.md")).toBe("wiki/doors/spec.md")
    // Legacy bare stems pass through unchanged for backward compatibility
    expect(toCanonicalPageId("/proj", "rope")).toBe("rope")
  })

  it("indexes duplicate-stem files in different folders with distinct canonical pageIds", async () => {
    mockListDirectory.mockResolvedValueOnce([
      {
        name: "doors",
        path: "/proj/wiki/doors",
        is_dir: true,
        children: [{ name: "spec.md", path: "/proj/wiki/doors/spec.md", is_dir: false }],
      },
      {
        name: "gypsum",
        path: "/proj/wiki/gypsum",
        is_dir: true,
        children: [{ name: "spec.md", path: "/proj/wiki/gypsum/spec.md", is_dir: false }],
      },
    ])
    mockReadFile
      .mockResolvedValueOnce("# 도어 규격\n\nABS 도어 규격 본문")
      .mockResolvedValueOnce("# 석고보드 규격\n\n방화 석고보드 12.5mm 규격 본문")
    mockHttpFetch.mockImplementation(async () => okEmbeddingResponse())
    mockInvoke.mockResolvedValue(undefined)

    const indexed = await embedAllPages("/proj", embedCfg)
    expect(indexed).toBe(2)

    const upserts = mockInvoke.mock.calls
      .filter(([cmd]) => cmd === "vector_upsert_chunks")
      .map(([, args]) => (args as { pageId: string }).pageId)
      .sort()
    expect(upserts).toEqual(["wiki/doors/spec.md", "wiki/gypsum/spec.md"])
  })
})

describe("P1 bi-temporal searchWiki contract", () => {
  it("forwards asOf to search_project and preserves temporal metadata on results", async () => {
    useWikiStore.setState({
      embeddingConfig: {
        enabled: false,
        endpoint: "",
        apiKey: "",
        model: "",
      },
    })
    mockInvoke.mockResolvedValueOnce({
      mode: "keyword",
      tokenHits: 1,
      vectorHits: 0,
      results: [
        {
          path: "wiki/pricing/gypsum-2025.md",
          title: "2025 석고보드 단가표",
          snippet: "일반 석고보드 9.5mm 3,900원",
          titleMatch: true,
          score: 120.5,
          images: [],
          validFrom: "2025-01-01",
          validTo: "2025-12-31",
          updatedAt: "2025-01-10",
          supersedes: undefined,
        },
      ],
    })

    const results = await searchWiki("/proj", "석고보드 단가", { asOf: "2025-06-01", topK: 5 })

    expect(mockInvoke).toHaveBeenCalledWith("search_project", {
      projectPath: "/proj",
      query: "석고보드 단가",
      topK: 5,
      includeContent: false,
      queryEmbedding: null,
      embeddingConfig: useWikiStore.getState().embeddingConfig,
      asOf: "2025-06-01",
    })
    expect(results).toHaveLength(1)
    expect(results[0].path).toBe("/proj/wiki/pricing/gypsum-2025.md")
    expect(results[0].validFrom).toBe("2025-01-01")
    expect(results[0].validTo).toBe("2025-12-31")
    expect(results[0].updatedAt).toBe("2025-01-10")
  })
})
