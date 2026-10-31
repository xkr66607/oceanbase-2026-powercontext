export interface Kb {
  id: string;
  name: string;
  description: string;
  modelId: string;
  dimension: number;
  docCount: number;
  chunkCount: number;
  createdAt: number;
  updatedAt: number;
  collectionName: string;
}

export interface KbDocument {
  id: string;
  kbId: string;
  title: string;
  sourceName: string;
  mime: string;
  sizeBytes: number;
  chunkCount: number;
  contentHash: string;
  importedAt: number;
  updatedAt: number;
}

export interface DocumentDetail extends KbDocument {
  content: string;
  chunks: Array<{ id: string; chunkIndex: number; charStart: number; charEnd: number; text: string }>;
}

export interface ImportResult {
  kb: Kb;
  results: Array<{
    title: string;
    status: "imported" | "duplicate" | "error" | "warning";
    documentId?: string;
    chunks?: number;
    insertMs?: number;
    error?: string;
    existingTitle?: string;
  }>;
  timings: { totalMs: number; refreshIndexMs: number | null; verifyIndexMs: number | null };
  indexVerified: boolean | null;
}

export interface SearchHit {
  id: string;
  documentId: string;
  title: string;
  sourceName: string;
  mime: string;
  chunkIndex: number;
  charStart: number;
  charEnd: number;
  text: string;
  score: number | null;
}

export interface SearchResponse {
  kb: Kb;
  mode: "hybrid" | "vector";
  rank: "rrf" | "cosine" | "none";
  candidateK: number;
  totalIndexedChunks: number;
  results: SearchHit[];
  fulltextQuery?: string;
  timings: { seekdbMs: number; totalMs: number };
  client?: {
    inferenceBackend: string;
    modelDtype: string;
    queryEmbeddingMs: number | null;
  };
}

export interface Health {
  ok: boolean;
  service: string;
  seekdb: {
    engine: string;
    version: string;
    database: string;
    path: string;
    fulltextAnalyzer: string;
    vectorIndex: { type: string; distance: string; dimension: number };
  };
  model: {
    id: string;
    revision: string;
    dimension: number;
    runtime: string;
    execution: string;
    variants: Record<string, string>;
  };
}

export class ApiClientError extends Error {
  status: number;
  code: string;
  details?: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(options.headers ?? {}),
    },
  });
  const text = await response.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { raw: text };
  }
  if (!response.ok) {
    const error = (data as { error?: { code?: string; message?: string; details?: unknown } })?.error;
    throw new ApiClientError(
      response.status,
      error?.code ?? "HTTP_ERROR",
      error?.message ?? `请求失败（HTTP ${response.status}）`,
      error?.details,
    );
  }
  return data as T;
}

export const api = {
  health: () => request<Health>("/api/health"),
  listKbs: () => request<{ kbs: Kb[] }>("/api/kbs"),
  createKb: (name: string, description = "") =>
    request<{ kb: Kb }>("/api/kbs", {
      method: "POST",
      body: JSON.stringify({ name, description }),
    }),
  updateKb: (id: string, patch: { name?: string; description?: string }) =>
    request<{ kb: Kb }>(`/api/kbs/${id}`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  deleteKb: (id: string) =>
    request<{ id: string; deleted: boolean }>(`/api/kbs/${id}`, { method: "DELETE" }),
  listDocuments: (id: string, limit = 100) =>
    request<{ documents: KbDocument[] }>(`/api/kbs/${id}/documents?limit=${limit}`),
  importDocuments: (
    id: string,
    documents: Array<{
      title: string;
      sourceName: string;
      mime: string;
      sizeBytes: number;
      content: string;
      contentHash: string;
      chunks: Array<{ text: string; charStart: number; charEnd: number; embedding: number[] }>;
    }>,
  ) =>
    request<ImportResult>(`/api/kbs/${id}/documents/import`, {
      method: "POST",
      body: JSON.stringify({ documents }),
    }),
  getDocument: (kbId: string, documentId: string) =>
    request<{ document: DocumentDetail }>(`/api/kbs/${kbId}/documents/${documentId}`),
  deleteDocument: (kbId: string, documentId: string) =>
    request<{ deleted: boolean; timings: { refreshIndexMs: number | null } }>(
      `/api/kbs/${kbId}/documents/${documentId}`,
      { method: "DELETE" },
    ),
  search: (
    kbId: string,
    body: {
      query: string;
      keyword?: string;
      embedding: number[];
      topK?: number;
      mode?: "hybrid" | "vector";
      client?: {
        inferenceBackend: string;
        modelDtype: string;
        queryEmbeddingMs: number;
      };
    },
  ) =>
    request<SearchResponse>(`/api/kbs/${kbId}/search`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  saveSession: (
    sessionId: string,
    body: { activeKbId: string | null; lastQuery: string; inferenceBackend: string },
  ) =>
    request<{ session: unknown }>(`/api/sessions/${sessionId}`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getSession: (sessionId: string) =>
    request<{
      session: {
        sessionId: string;
        activeKbId: string | null;
        lastQuery: string;
        inferenceBackend: string;
      } | null;
    }>(`/api/sessions/${sessionId}`),
};