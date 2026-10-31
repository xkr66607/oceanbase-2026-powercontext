import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type FormEvent,
} from "react";
import {
  api,
  ApiClientError,
  type DocumentDetail,
  type Health,
  type ImportResult,
  type Kb,
  type KbDocument,
  type SearchHit,
  type SearchResponse,
} from "./lib/api";
import {
  createEmbeddingEngine,
  type BackendPreference,
  type EmbeddingEngine,
  type LoadProgress,
} from "./lib/embeddings";
import { chunkText, makeEmbeddingInput } from "./lib/chunker";
import { BATCH_BENCH_TEXTS } from "./lib/bench";
import {
  formatBytes,
  isSupportedFile,
  MAX_FILE_BYTES,
  parseTextFile,
  parsedTextDocument,
  sha256,
  type ParsedFile,
} from "./lib/files";
import { extractHighlightTerms, formatDate, formatMs, formatNumber, truncate } from "./lib/text";
import { DocumentModal } from "./components/DocumentModal";
import { Modal } from "./components/Modal";
import { ResultList } from "./components/ResultList";
import {
  ArrowIcon,
  ChevronIcon,
  CpuIcon,
  DatabaseIcon,
  FileIcon,
  InfoIcon,
  LayersIcon,
  PlusIcon,
  RefreshIcon,
  SearchIcon,
  ShieldIcon,
  SparkIcon,
  TrashIcon,
  UploadIcon,
} from "./components/Icons";

const ACTIVE_KB_KEY = "stepfun.activeKb";
const SESSION_KEY = "stepfun.sessionId";
const PREFERENCE_KEY = "stepfun.backendPreference";
const FIRST_RUN_KEY = "stepfun.firstRunDone";
const QUERY_HISTORY_KEY = "stepfun.queryHistory";

const SUGGESTIONS = [
  "如何在浏览器里用 WebGPU 加速向量化？",
  "seekdb 的混合检索是怎么融合的？",
  "INT8 量化后模型小多少？",
  "我的文档会不会上传到云端？",
];

type EngineStatus = "loading" | "ready" | "error";

interface EngineInfo {
  backend: "webgpu" | "wasm";
  dtype: "fp16" | "int8";
  loadMs: number;
  fallbackReason: string | null;
  adapter: string | null;
  batchSize: number;
}

type ImportStatus =
  | "queued"
  | "parsing"
  | "chunking"
  | "embedding"
  | "uploading"
  | "done"
  | "duplicate"
  | "error";

interface ImportItem {
  key: string;
  title: string;
  size: number;
  status: ImportStatus;
  progress: number;
  chunks: number;
  message: string;
}

interface IngestInput {
  title: string;
  size: number;
  parsed?: ParsedFile;
  error?: string;
}

interface LastImportSummary {
  imported: number;
  duplicates: number;
  errors: number;
  chunks: number;
  refreshMs: number | null;
  totalMs: number | null;
  indexVerified: boolean | null;
  embeddingMs: number;
  embeddingChars: number;
}

interface SearchMeta {
  rank: "rrf" | "cosine" | "none";
  endToEndMs: number;
  embeddingMs: number;
  seekdbMs: number;
  serverMs: number;
  candidateK: number;
  mode: "hybrid" | "vector";
  fulltextQuery?: string;
  inferenceBackend?: string;
  modelDtype?: string;
}

function getSessionId() {
  const existing = localStorage.getItem(SESSION_KEY);
  if (existing && /^[a-zA-Z0-9_-]{8,64}$/.test(existing)) return existing;
  const next = crypto.randomUUID().replace(/-/g, "").slice(0, 24);
  localStorage.setItem(SESSION_KEY, next);
  return next;
}

function getPreference(): BackendPreference {
  const value = localStorage.getItem(PREFERENCE_KEY);
  return value === "webgpu" || value === "wasm" || value === "auto" ? value : "auto";
}

function preferenceLabel(value: BackendPreference) {
  if (value === "webgpu") return "强制 WebGPU";
  if (value === "wasm") return "仅 WASM";
  return "自动选择";
}

function statusLabel(status: ImportStatus) {
  switch (status) {
    case "queued":
      return "排队";
    case "parsing":
      return "解析";
    case "chunking":
      return "切块";
    case "embedding":
      return "本地向量化";
    case "uploading":
      return "写入 seekdb";
    case "done":
      return "已完成";
    case "duplicate":
      return "已存在";
    case "error":
      return "失败";
  }
}

function upsertKb(list: Kb[], next: Kb) {
  const index = list.findIndex((kb) => kb.id === next.id);
  if (index === -1) return [next, ...list];
  const copy = [...list];
  copy[index] = next;
  return copy;
}

export default function App() {
  const sessionId = useMemo(getSessionId, []);
  const [health, setHealth] = useState<Health | null>(null);
  const [kbs, setKbs] = useState<Kb[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const activeIdRef = useRef<string | null>(null);
  useEffect(() => {
    activeIdRef.current = activeId;
  }, [activeId]);
  const [docs, setDocs] = useState<KbDocument[]>([]);
  const [dbStatus, setDbStatus] = useState<"loading" | "ready" | "error">("loading");
  const [dbError, setDbError] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);
  const [docsLoading, setDocsLoading] = useState(false);

  const [preference, setPreference] = useState<BackendPreference>(getPreference);
  const [engineStatus, setEngineStatus] = useState<EngineStatus>("loading");
  const [engineInfo, setEngineInfo] = useState<EngineInfo | null>(null);
  const [engineError, setEngineError] = useState<string | null>(null);
  const [engineProgress, setEngineProgress] = useState<LoadProgress | null>(null);
  const engineRef = useRef<EmbeddingEngine | null>(null);
  const enginePromiseRef = useRef<Promise<EmbeddingEngine> | null>(null);

  const [query, setQuery] = useState("");
  const [keyword, setKeyword] = useState("");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [searchMode, setSearchMode] = useState<"hybrid" | "vector">("hybrid");
  const [topK, setTopK] = useState(10);
  const [results, setResults] = useState<SearchHit[]>([]);
  const [searchMeta, setSearchMeta] = useState<SearchMeta | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [searching, setSearching] = useState(false);
  const [searched, setSearched] = useState(false);
  const [queryHistory, setQueryHistory] = useState<string[]>(() => {
    try {
      const parsed = JSON.parse(localStorage.getItem(QUERY_HISTORY_KEY) ?? "[]");
      return Array.isArray(parsed) ? parsed.slice(0, 5) : [];
    } catch {
      return [];
    }
  });

  const [importItems, setImportItems] = useState<ImportItem[]>([]);
  const [importing, setImporting] = useState(false);
  const [lastImport, setLastImport] = useState<LastImportSummary | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [pasteOpen, setPasteOpen] = useState(false);
  const [pasteTitle, setPasteTitle] = useState("");
  const [pasteBody, setPasteBody] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [newKbName, setNewKbName] = useState("");
  const [newKbDescription, setNewKbDescription] = useState("");
  const [creatingKb, setCreatingKb] = useState(false);
  const [docModal, setDocModal] = useState<{
    documentId: string | null;
    focusChunkIndex: number | null;
    initial?: DocumentDetail | null;
  }>({ documentId: null, focusChunkIndex: null });
  const [diagnosticsOpen, setDiagnosticsOpen] = useState(false);
  const [batchBench, setBatchBench] = useState<{
    backend: string;
    dtype: string;
    rows: Array<{ batchSize: number; totalMs: number; itemsPerSecond: number; charsPerSecond: number }>;
  } | null>(null);
  const [batchBenchRunning, setBatchBenchRunning] = useState(false);
  const [toast, setToast] = useState<{ kind: "ok" | "error" | "info"; text: string } | null>(null);

  const activeKb = useMemo(
    () => kbs.find((kb) => kb.id === activeId) ?? null,
    [kbs, activeId],
  );

  const notify = useCallback((kind: "ok" | "error" | "info", text: string) => {
    setToast({ kind, text });
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 4500);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const loadKbs = useCallback(async () => {
    const response = await api.listKbs();
    setKbs(response.kbs);
    return response.kbs;
  }, []);

  const bootstrap = useCallback(async () => {
    setDbStatus("loading");
    setDbError(null);
    let lastError: Error | null = null;
    for (let attempt = 0; attempt < 4; attempt += 1) {
      try {
        const [healthResponse, kbResponse] = await Promise.all([api.health(), api.listKbs()]);
        let list = kbResponse.kbs;
        if (list.length === 0 && !localStorage.getItem(FIRST_RUN_KEY)) {
          try {
            const { kb } = await api.createKb("我的知识库", "本地向量 + seekdb 混合检索");
            list = [kb];
          } catch (error) {
            lastError = error as Error;
          }
        }
        localStorage.setItem(FIRST_RUN_KEY, "1");
        setHealth(healthResponse);
        setKbs(list);
        const savedSession = await api.getSession(sessionId).catch(() => null);
        const stored = localStorage.getItem(ACTIVE_KB_KEY);
        const preferred =
          list.find((kb) => kb.id === stored) ??
          list.find((kb) => kb.id === savedSession?.session?.activeKbId) ??
          list[0];
        setActiveId(preferred?.id ?? null);
        setDbStatus("ready");
        return;
      } catch (error) {
        lastError = error as Error;
        await new Promise((resolve) => window.setTimeout(resolve, 900));
      }
    }
    setDbStatus("error");
    setDbError(lastError?.message ?? "无法连接本地服务");
  }, [sessionId]);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  useEffect(() => {
    if (!activeId) {
      setDocs([]);
      return;
    }
    let cancelled = false;
    setDocs([]);
    setDocsLoading(true);
    api
      .listDocuments(activeId, 200)
      .then(({ documents }) => {
        if (!cancelled) setDocs(documents);
      })
      .catch((error: Error) => {
        if (!cancelled) notify("error", error.message);
      })
      .finally(() => {
        if (!cancelled) setDocsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeId, refreshTick, notify]);

  useEffect(() => {
    if (activeId) localStorage.setItem(ACTIVE_KB_KEY, activeId);
    setResults([]);
    setSearchMeta(null);
    setSearched(false);
    setSearchError(null);
  }, [activeId]);

  useEffect(() => {
    if (dbStatus !== "ready") return;
    const timer = window.setTimeout(() => {
      void api
        .saveSession(sessionId, {
          activeKbId: activeId,
          lastQuery: query,
          inferenceBackend: engineInfo?.backend ?? "",
        })
        .catch(() => {});
    }, 300);
    return () => window.clearTimeout(timer);
  }, [activeId, query, engineInfo?.backend, sessionId, dbStatus]);

  const startEngine = useCallback(async (nextPreference: BackendPreference) => {
    if (engineRef.current) return engineRef.current;
    if (enginePromiseRef.current) return enginePromiseRef.current;
    setEngineStatus("loading");
    setEngineError(null);
    setEngineProgress({ stage: "configure", message: "准备本地推理引擎" });
    const promise = createEmbeddingEngine({
      preference: nextPreference,
      onProgress: (progress) => setEngineProgress(progress),
    })
      .then(async (engine) => {
        engineRef.current = engine;
        setEngineInfo({
          backend: engine.backend,
          dtype: engine.dtype,
          loadMs: engine.loadMs,
          fallbackReason: engine.fallbackReason,
          adapter: engine.adapter,
          batchSize: engine.batchSize,
        });
        setEngineStatus("ready");
        setEngineProgress({ stage: "ready", message: "本地推理引擎已就绪" });
        return engine;
      })
      .catch((error: Error) => {
        engineRef.current = null;
        setEngineStatus("error");
        setEngineError(error.message);
        throw error;
      })
      .finally(() => {
        enginePromiseRef.current = null;
      });
    enginePromiseRef.current = promise;
    return promise;
  }, []);

  useEffect(() => {
    void startEngine(getPreference()).catch(() => {});
    return () => {
      const engine = engineRef.current;
      engineRef.current = null;
      if (engine) void engine.dispose().catch(() => {});
    };
  }, [startEngine]);

  const ensureEngine = useCallback(async () => {
    if (engineRef.current) return engineRef.current;
    return startEngine(preference);
  }, [startEngine, preference]);

  const changePreference = useCallback(
    async (next: BackendPreference) => {
      if (next === preference) return;
      setPreference(next);
      localStorage.setItem(PREFERENCE_KEY, next);
      const old = engineRef.current;
      engineRef.current = null;
      setEngineInfo(null);
      setEngineStatus("loading");
      setEngineError(null);
      setResults([]);
      setSearchMeta(null);
      setSearched(false);
      if (old) await old.dispose().catch(() => {});
      void startEngine(next).catch(() => {});
    },
    [preference, startEngine],
  );

  const createKb = useCallback(
    async (name: string, description: string) => {
      const { kb } = await api.createKb(name.trim(), description.trim());
      setKbs((current) => [kb, ...current]);
      setActiveId(kb.id);
      setCreateOpen(false);
      setNewKbName("");
      setNewKbDescription("");
      notify("ok", `已创建「${kb.name}」`);
      return kb;
    },
    [notify],
  );

  const handleCreateKb = async (event: FormEvent) => {
    event.preventDefault();
    if (!newKbName.trim()) return;
    setCreatingKb(true);
    try {
      await createKb(newKbName, newKbDescription);
    } catch (error) {
      notify("error", (error as Error).message);
    } finally {
      setCreatingKb(false);
    }
  };

  const ensureActiveKb = useCallback(async () => {
    if (activeKb) return activeKb;
    if (kbs[0]) {
      setActiveId(kbs[0].id);
      return kbs[0];
    }
    return createKb("我的知识库", "本地向量 + seekdb 混合检索");
  }, [activeKb, kbs, createKb]);

  const refreshDocs = useCallback(() => setRefreshTick((value) => value + 1), []);

  const ingest = useCallback(
    async (inputs: IngestInput[]) => {
      if (importing) {
        notify("info", "当前已有导入任务在进行");
        return;
      }
      if (!inputs.length) return;
      let kb: Kb;
      let engine: EmbeddingEngine;
      try {
        kb = await ensureActiveKb();
        engine = await ensureEngine();
      } catch (error) {
        notify("error", (error as Error).message);
        return;
      }
      setImporting(true);
      const items: ImportItem[] = inputs.map((input, index) => ({
        key: `${Date.now()}-${index}-${input.title}`,
        title: input.title,
        size: input.size,
        status: input.error ? "error" : "queued",
        progress: 0,
        chunks: 0,
        message: input.error ?? "等待处理",
      }));
      setImportItems([...items]);
      setLastImport(null);
      const payload: Array<{
        title: string;
        sourceName: string;
        mime: string;
        sizeBytes: number;
        content: string;
        contentHash: string;
        chunks: Array<{ text: string; charStart: number; charEnd: number; embedding: number[] }>;
      }> = [];
      const payloadIndexes: number[] = [];
      const existingHashes = new Set(docs.map((doc) => doc.contentHash));
      let imported = 0;
      let duplicates = 0;
      let errors = inputs.filter((input) => input.error).length;
      let chunkTotal = 0;
      let refreshMs: number | null = null;
      let totalMs: number | null = null;
      let indexVerified: boolean | null = null;
      let embeddingMs = 0;
      let embeddingChars = 0;

      for (let index = 0; index < inputs.length; index += 1) {
        const input = inputs[index];
        const item = items[index];
        if (!input.parsed) {
          item.status = "error";
          item.message = input.error ?? "无法解析文件";
          setImportItems([...items]);
          continue;
        }
        item.status = "chunking";
        item.message = "按段落切块";
        setImportItems([...items]);
        const parsed = input.parsed;
        const chunks = chunkText(parsed.content);
        item.chunks = chunks.length;
        if (!chunks.length) {
          item.status = "error";
          item.message = "没有可索引的文本";
          errors += 1;
          setImportItems([...items]);
          continue;
        }
        const contentHash = await sha256(parsed.content);
        if (existingHashes.has(contentHash)) {
          item.status = "duplicate";
          item.progress = 1;
          item.message = "相同内容已存在，跳过";
          duplicates += 1;
          setImportItems([...items]);
          continue;
        }
        existingHashes.add(contentHash);
        item.status = "embedding";
        item.message = `本地向量化 ${chunks.length} 个分块`;
        setImportItems([...items]);
        try {
          const embeddingInputs = chunks.map((chunk) =>
            makeEmbeddingInput(parsed.title, chunk.text),
          );
          const embedStarted = performance.now();
          const embedded = await engine.embedDocuments(embeddingInputs, {
            batchSize: engine.batchSize,
            onProgress: (done, total) => {
              item.progress = total ? done / total : 0;
              item.message = `本地向量化 ${done}/${total}`;
              setImportItems([...items]);
            },
          });
          embeddingMs += performance.now() - embedStarted;
          embeddingChars += embeddingInputs.reduce((sum, text) => sum + text.length, 0);
          item.progress = 1;
          item.status = "queued";
          item.message = "等待写入 seekdb";
          payload.push({
            title: parsed.title,
            sourceName: parsed.sourceName,
            mime: parsed.mime,
            sizeBytes: parsed.sizeBytes,
            content: parsed.content,
            contentHash,
            chunks: chunks.map((chunk, chunkIndex) => ({
              text: chunk.text,
              charStart: chunk.charStart,
              charEnd: chunk.charEnd,
              embedding: embedded.vectors[chunkIndex],
            })),
          });
          payloadIndexes.push(index);
          chunkTotal += chunks.length;
          setImportItems([...items]);
        } catch (error) {
          item.status = "error";
          item.message = (error as Error).message;
          errors += 1;
          setImportItems([...items]);
        }
      }

      if (payload.length) {
        for (const payloadIndex of payloadIndexes) {
          items[payloadIndex].status = "uploading";
          items[payloadIndex].message = "写入 seekdb 并刷新索引";
        }
        setImportItems([...items]);
        for (let offset = 0; offset < payload.length; offset += 8) {
          const batch = payload.slice(offset, offset + 8);
          const batchItems = payloadIndexes.slice(offset, offset + 8);
          try {
            const response: ImportResult = await api.importDocuments(kb.id, batch);
            setKbs((current) => upsertKb(current, response.kb));
            refreshMs = (refreshMs ?? 0) + (response.timings.refreshIndexMs ?? 0);
            totalMs = (totalMs ?? 0) + (response.timings.totalMs ?? 0);
            indexVerified = response.indexVerified;
            const coreResults = response.results.filter((result) => result.status !== "warning");
            coreResults.forEach((result, resultIndex) => {
              const item = items[batchItems[resultIndex]];
              if (!item) return;
              if (result.status === "imported") {
                item.status = "done";
                item.progress = 1;
                item.message = `已写入 ${result.chunks ?? item.chunks} 个分块`;
                imported += 1;
              } else if (result.status === "duplicate") {
                item.status = "duplicate";
                item.progress = 1;
                item.message = "相同内容已存在，跳过";
                duplicates += 1;
              } else {
                item.status = "error";
                item.message = result.error ?? "写入失败";
                errors += 1;
              }
            });
          } catch (error) {
            for (const itemIndex of batchItems) {
              items[itemIndex].status = "error";
              items[itemIndex].message = (error as Error).message;
              errors += 1;
            }
          }
          setImportItems([...items]);
        }
      }

      setLastImport({
        imported,
        duplicates,
        errors,
        chunks: chunkTotal,
        refreshMs,
        totalMs,
        indexVerified,
        embeddingMs: Math.round(embeddingMs * 10) / 10,
        embeddingChars,
      });
      setImporting(false);
      await loadKbs().catch(() => {});
      if (activeIdRef.current === kb.id) refreshDocs();
      if (imported > 0) {
        notify("ok", `已导入 ${imported} 个文档，${chunkTotal} 个分块进入 seekdb`);
      } else if (errors > 0) {
        notify("error", "导入失败，请查看文件状态");
      } else if (duplicates > 0) {
        notify("info", "这些文档已经在当前知识库中");
      }
    },
    [docs, ensureActiveKb, ensureEngine, importing, loadKbs, notify, refreshDocs],
  );

  const handleFiles = useCallback(
    async (fileList: FileList | File[]) => {
      const files = Array.from(fileList);
      if (!files.length) return;
      const inputs: IngestInput[] = [];
      for (const file of files) {
        if (!isSupportedFile(file)) {
          inputs.push({
            title: file.name,
            size: file.size,
            error: "不支持的格式（请使用 txt / md / csv / json / html 等文本文件）",
          });
          continue;
        }
        if (file.size > MAX_FILE_BYTES) {
          inputs.push({ title: file.name, size: file.size, error: "文件超过 2 MB 上限" });
          continue;
        }
        try {
          const parsed = await parseTextFile(file);
          inputs.push({ title: parsed.title, size: parsed.sizeBytes, parsed });
        } catch (error) {
          inputs.push({ title: file.name, size: file.size, error: (error as Error).message });
        }
      }
      await ingest(inputs);
    },
    [ingest],
  );

  const onFileInput = (event: ChangeEvent<HTMLInputElement>) => {
    if (event.target.files) void handleFiles(event.target.files);
    event.target.value = "";
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragActive(false);
    if (event.dataTransfer.files) void handleFiles(event.dataTransfer.files);
  };

  const loadSample = async () => {
    try {
      const response = await fetch("/sample-corpus.json");
      if (!response.ok) throw new Error("示例语料加载失败");
      const data = (await response.json()) as Array<{
        title: string;
        sourceName: string;
        content: string;
      }>;
      const inputs: IngestInput[] = data.map((entry) => {
        const parsed: ParsedFile = {
          title: entry.title,
          sourceName: entry.sourceName,
          mime: "text/markdown",
          sizeBytes: new Blob([entry.content]).size,
          content: entry.content,
        };
        return { title: parsed.title, size: parsed.sizeBytes, parsed };
      });
      await ingest(inputs);
    } catch (error) {
      notify("error", (error as Error).message);
    }
  };

  const handlePaste = async (event: FormEvent) => {
    event.preventDefault();
    try {
      const parsed = parsedTextDocument({
        title: pasteTitle || "粘贴的笔记",
        content: pasteBody,
        sourceName: "pasted-note.txt",
        mime: "text/plain",
      });
      setPasteOpen(false);
      setPasteTitle("");
      setPasteBody("");
      await ingest([{ title: parsed.title, size: parsed.sizeBytes, parsed }]);
    } catch (error) {
      notify("error", (error as Error).message);
    }
  };

  const runSearch = async (event?: FormEvent, overrideQuery?: string) => {
    event?.preventDefault();
    const cleanQuery = (overrideQuery ?? query).trim();
    if (!cleanQuery) {
      notify("info", "请输入要检索的问题");
      return;
    }
    if (!activeKb) {
      notify("info", "请先创建知识库");
      return;
    }
    if (!docs.length && activeKb.docCount === 0) {
      notify("info", "当前知识库还没有文档，先导入或载入示例语料");
      return;
    }
    setSearching(true);
    setSearchError(null);
    setSearched(true);
    const started = performance.now();
    try {
      const engine = await ensureEngine();
      const embedded = await engine.embedQuery(cleanQuery);
      const response: SearchResponse = await api.search(activeKb.id, {
        query: cleanQuery,
        keyword: keyword.trim() || undefined,
        embedding: embedded.vector,
        topK,
        mode: searchMode,
        client: {
          inferenceBackend: engine.backend,
          modelDtype: engine.dtype,
          queryEmbeddingMs: embedded.ms,
        },
      });
      if (activeIdRef.current !== activeKb.id) return;
      const finished = performance.now();
      setResults(response.results);
      setSearchMeta({
        rank: response.rank,
        endToEndMs: Math.round((finished - started) * 10) / 10,
        embeddingMs: embedded.ms,
        seekdbMs: response.timings.seekdbMs,
        serverMs: response.timings.totalMs,
        candidateK: response.candidateK,
        mode: response.mode,
        fulltextQuery: response.fulltextQuery,
        inferenceBackend: response.client?.inferenceBackend ?? engine.backend,
        modelDtype: response.client?.modelDtype ?? engine.dtype,
      });
      setQuery(cleanQuery);
      const history = [cleanQuery, ...queryHistory.filter((item) => item !== cleanQuery)].slice(0, 5);
      setQueryHistory(history);
      localStorage.setItem(QUERY_HISTORY_KEY, JSON.stringify(history));
      if (query !== cleanQuery) setQuery(cleanQuery);
    } catch (error) {
      const message =
        error instanceof ApiClientError ? error.message : (error as Error)?.message ?? "检索失败";
      setSearchError(message);
      notify("error", message);
    } finally {
      setSearching(false);
    }
  };

  const openDocument = (hit: SearchHit) => {
    setDocModal({
      documentId: hit.documentId,
      focusChunkIndex: hit.chunkIndex,
    });
  };

  const deleteDocument = async (doc: KbDocument) => {
    if (!activeKb) return;
    if (!window.confirm(`删除「${doc.title}」及其所有向量分块？`)) return;
    try {
      await api.deleteDocument(activeKb.id, doc.id);
      refreshDocs();
      await loadKbs();
      notify("ok", `已删除「${doc.title}」`);
    } catch (error) {
      notify("error", (error as Error).message);
    }
  };

  const deleteKb = async (kb: Kb) => {
    if (!window.confirm(`删除知识库「${kb.name}」及其所有文档？此操作不可撤销。`)) return;
    try {
      await api.deleteKb(kb.id);
      const remaining = kbs.filter((item) => item.id !== kb.id);
      setKbs(remaining);
      if (activeId === kb.id) setActiveId(remaining[0]?.id ?? null);
      notify("ok", `已删除「${kb.name}」`);
    } catch (error) {
      notify("error", (error as Error).message);
    }
  };

  const renameKb = async (kb: Kb) => {
    const name = window.prompt("新的知识库名称", kb.name)?.trim();
    if (!name || name === kb.name) return;
    try {
      const { kb: updated } = await api.updateKb(kb.id, { name });
      setKbs((current) => upsertKb(current, updated));
      notify("ok", "名称已更新");
    } catch (error) {
      notify("error", (error as Error).message);
    }
  };

  const runBatchBenchmark = async () => {
    setBatchBenchRunning(true);
    try {
      const engine = await ensureEngine();
      const chars = BATCH_BENCH_TEXTS.reduce((sum, text) => sum + text.length, 0);
      const rows = [];
      for (const batchSize of [1, 8, 16]) {
        const result = await engine.embedDocuments(BATCH_BENCH_TEXTS, { batchSize });
        rows.push({
          batchSize,
          totalMs: result.totalMs,
          itemsPerSecond: Math.round((BATCH_BENCH_TEXTS.length / result.totalMs) * 1000),
          charsPerSecond: Math.round((chars / result.totalMs) * 1000),
        });
      }
      setBatchBench({ backend: engine.backend, dtype: engine.dtype, rows });
      notify("ok", "批处理基准完成");
    } catch (error) {
      notify("error", (error as Error).message);
    } finally {
      setBatchBenchRunning(false);
    }
  };

  const exportDiagnostics = () => {
    const payload = {
      exportedAt: new Date().toISOString(),
      app: "StepKnow / stepfun × seekdb",
      userAgent: navigator.userAgent,
      health,
      engine: engineInfo,
      engineProgress,
      preference,
      activeKb,
      counts: { docs: docs.length, chunks: activeKb?.chunkCount ?? 0 },
      lastImport,
      lastSearch: searchMeta,
      batchBench,
      results: results.map((hit) => ({ title: hit.title, score: hit.score, chunk: hit.chunkIndex })),
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "stepknow-run-record.json";
    anchor.click();
    URL.revokeObjectURL(url);
  };

  const terms = useMemo(
    () => extractHighlightTerms(query, keyword),
    [query, keyword],
  );

  const backendCopy = engineInfo
    ? `${engineInfo.backend === "webgpu" ? "WebGPU" : "WASM"} · ${engineInfo.dtype.toUpperCase()}`
    : engineStatus === "loading"
      ? "推理引擎加载中"
      : "推理引擎未就绪";

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="StepKnow 首页">
          <span className="brand-mark">知</span>
          <span className="brand-copy">
            <strong>步知</strong>
            <span>StepKnow</span>
          </span>
        </a>
        <div className="topbar-center">
          <span className="topbar-route">/ 本地知识库</span>
          <span className="topbar-tag">POWERCONTEXT · 2026</span>
        </div>
        <div className="topbar-actions">
          <button
            className={`engine-badge engine-${engineStatus}`}
            onClick={() => setDiagnosticsOpen(true)}
            title={engineInfo?.fallbackReason ?? engineInfo?.adapter ?? "查看运行状态"}
          >
            <span className="status-dot" />
            <span>{backendCopy}</span>
            {engineInfo ? <span className="engine-latency">{formatMs(engineInfo.loadMs)}</span> : null}
          </button>
          <label className="backend-select">
            <CpuIcon />
            <select
              value={preference}
              disabled={engineStatus === "loading"}
              onChange={(event) => void changePreference(event.target.value as BackendPreference)}
              aria-label="推理后端"
            >
              <option value="auto">自动（优先 WebGPU）</option>
              <option value="webgpu">强制 WebGPU</option>
              <option value="wasm">仅 WASM</option>
            </select>
            <ChevronIcon />
          </label>
          <button className="ghost-button diagnostics-button" onClick={() => setDiagnosticsOpen(true)}>
            <InfoIcon /> 运行状态
          </button>
        </div>
      </header>

      <div className="layout">
        <aside className="sidebar">
          <div className="sidebar-heading">
            <span>知识库</span>
            <button className="icon-button soft" onClick={() => setCreateOpen(true)} aria-label="新建知识库">
              <PlusIcon />
            </button>
          </div>
          <div className="kb-list">
            {kbs.map((kb) => (
              <button
                key={kb.id}
                className={`kb-item ${kb.id === activeId ? "active" : ""}`}
                onClick={() => setActiveId(kb.id)}
              >
                <span className="kb-glyph">{kb.name.slice(0, 1)}</span>
                <span className="kb-item-copy">
                  <strong>{kb.name}</strong>
                  <span>
                    {formatNumber(kb.docCount)} 文档 · {formatNumber(kb.chunkCount)} 块
                  </span>
                </span>
                {kb.id === activeId ? <span className="kb-active-dot" /> : null}
              </button>
            ))}
            {!kbs.length && dbStatus === "ready" ? (
              <button className="empty-kb" onClick={() => setCreateOpen(true)}>
                <PlusIcon /> 创建第一个知识库
              </button>
            ) : null}
          </div>
          <button className="new-kb-button" onClick={() => setCreateOpen(true)}>
            <PlusIcon /> 新建知识库
          </button>

          <div className="sidebar-spacer" />
          <div className={`db-card ${dbStatus}`}>
            <div className="db-card-top">
              <DatabaseIcon />
              <span>
                <strong>seekdb embedded</strong>
                <small>{dbStatus === "ready" ? health?.seekdb.version : dbStatus === "loading" ? "连接中…" : "未连接"}</small>
              </span>
              <span className="status-dot" />
            </div>
            <div className="db-card-detail">
              <span>127.0.0.1 · 本机数据目录</span>
              <span>IK 全文 + HNSW 向量</span>
            </div>
          </div>
          <div className="privacy-note">
            <ShieldIcon />
            <p>
              向量在浏览器内计算；原文、向量与索引写入本机 seekdb。没有云端推理调用。
            </p>
          </div>
        </aside>

        <main className="main">
          {dbStatus === "error" ? (
            <div className="callout callout-error">
              <strong>本地 seekdb 服务未连接</strong>
              <span>{dbError}</span>
              <button className="ghost-button" onClick={() => void bootstrap()}>
                <RefreshIcon /> 重试
              </button>
            </div>
          ) : null}

          <section className="hero">
            <div className="hero-copy">
              <div className="eyebrow">
                STEPFUN × SEEKDB <span className="eyebrow-sep">/</span> EDGE RAG
              </div>
              <h1>
                把知识留在本机，
                <br />
                把检索交给 <em>seekdb</em>。
              </h1>
              <p className="hero-lede">
                浏览器本地加载 BGE embedding 模型，WebGPU 优先、自动降级 WASM。
                向量与原文写入 seekdb，由数据库完成向量 + 全文的 RRF 混合检索。
              </p>
            </div>
            <form className="search-box" onSubmit={(event) => void runSearch(event)}>
              <SearchIcon className="search-icon" />
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="问你的文档，例如：seekdb 如何做混合检索？"
                aria-label="检索问题"
              />
              <button className="primary-button" type="submit" disabled={searching}>
                {searching ? <span className="spinner" /> : <ArrowIcon />}
                <span>{searching ? "检索中" : "检索"}</span>
              </button>
            </form>
            <div className="search-options">
              <div className="suggestion-list">
                {queryHistory.length
                  ? queryHistory.slice(0, 3).map((item) => (
                      <button key={item} className="query-chip" onClick={() => void runSearch(undefined, item)}>
                        {truncate(item, 32)}
                      </button>
                    ))
                  : SUGGESTIONS.slice(0, 3).map((item) => (
                      <button key={item} className="query-chip" onClick={() => setQuery(item)}>
                        {truncate(item, 32)}
                      </button>
                    ))}
              </div>
              <button
                className="text-button"
                onClick={() => setShowAdvanced((value) => !value)}
                type="button"
              >
                高级检索 {showAdvanced ? "−" : "+"}
              </button>
            </div>
            {showAdvanced ? (
              <div className="advanced-panel">
                <label>
                  <span>全文关键词（可选）</span>
                  <input
                    value={keyword}
                    onChange={(event) => setKeyword(event.target.value)}
                    placeholder="留空时使用查询原文做全文匹配"
                  />
                </label>
                <label>
                  <span>检索模式</span>
                  <select
                    value={searchMode}
                    onChange={(event) => setSearchMode(event.target.value as "hybrid" | "vector")}
                  >
                    <option value="hybrid">向量 + 全文 · seekdb RRF</option>
                    <option value="vector">仅向量 · HNSW</option>
                  </select>
                </label>
                <label>
                  <span>返回条数</span>
                  <select value={topK} onChange={(event) => setTopK(Number(event.target.value))}>
                    <option value={5}>Top 5</option>
                    <option value={10}>Top 10</option>
                    <option value={20}>Top 20</option>
                  </select>
                </label>
              </div>
            ) : null}
            <div className="hero-stats">
              <div>
                <strong>{formatNumber(activeKb?.docCount ?? 0)}</strong>
                <span>文档</span>
              </div>
              <div>
                <strong>{formatNumber(activeKb?.chunkCount ?? 0)}</strong>
                <span>向量分块</span>
              </div>
              <div>
                <strong>512</strong>
                <span>向量维度</span>
              </div>
              <div>
                <strong>{health?.seekdb.version?.replace("5.7.25-OceanBase ", "").replace("seekdb-", "") ?? "–"}</strong>
                <span>seekdb</span>
              </div>
            </div>
          </section>

          <div className="workflow-strip">
            <span><b>01</b> 导入文本</span>
            <i />
            <span><b>02</b> 本地向量化</span>
            <i />
            <span><b>03</b> 写入 seekdb</span>
            <i />
            <span><b>04</b> 混合检索</span>
            <em>全程不调用云端推理 API</em>
          </div>

          <div className="content-grid">
            <section className="panel import-panel">
              <div className="panel-heading">
                <div>
                  <div className="eyebrow">INGEST · LOCAL EMBEDDING</div>
                  <h2>导入语料</h2>
                </div>
                <button className="text-button" onClick={() => setPasteOpen(true)}>
                  粘贴文本
                </button>
              </div>
              <div
                className={`dropzone ${dragActive ? "drag-active" : ""} ${importing ? "is-busy" : ""}`}
                onDragOver={(event) => {
                  event.preventDefault();
                  setDragActive(true);
                }}
                onDragLeave={() => setDragActive(false)}
                onDrop={onDrop}
              >
                <input
                  id="file-input"
                  type="file"
                  multiple
                  accept=".txt,.md,.markdown,.csv,.tsv,.json,.jsonl,.html,.htm,.log,.yaml,.yml,.xml,.ini,.conf,.sql,.ts,.js,.py,text/*"
                  onChange={onFileInput}
                  disabled={importing}
                />
                <label htmlFor="file-input" className="dropzone-label">
                  <span className="upload-orb"><UploadIcon /></span>
                  <strong>{dragActive ? "松开即可导入" : "拖入文本文件，或点击选择"}</strong>
                  <span>txt · md · csv · json · html · 代码文本，单文件 ≤ 2 MB</span>
                </label>
                <div className="dropzone-actions">
                  <button className="ghost-button" type="button" onClick={loadSample} disabled={importing}>
                    <SparkIcon /> 载入示例语料
                  </button>
                  <span className="dropzone-hint">首次导入会自动加载本地模型</span>
                </div>
              </div>

              {engineStatus === "error" ? (
                <div className="callout callout-error compact">
                  <span>推理引擎加载失败：{engineError}</span>
                  <button className="text-button" onClick={() => void startEngine(preference).catch(() => {})}>
                    重试
                  </button>
                </div>
              ) : null}
              {engineStatus === "loading" ? (
                <div className="load-progress">
                  <div className="load-progress-copy">
                    <span>{engineProgress?.message ?? "加载本地模型"}</span>
                    <span>{engineProgress?.percent != null ? `${engineProgress.percent}%` : ""}</span>
                  </div>
                  <div className="progress-track">
                    <span style={{ width: `${Math.min(100, engineProgress?.percent ?? 12)}%` }} />
                  </div>
                </div>
              ) : null}

              {importItems.length ? (
                <div className="import-list">
                  {importItems.map((item) => (
                    <div className={`import-item status-${item.status}`} key={item.key}>
                      <div className="import-item-top">
                        <span className="file-badge"><FileIcon /></span>
                        <div className="import-item-copy">
                          <strong>{item.title}</strong>
                          <span>
                            {formatBytes(item.size)}
                            {item.chunks ? ` · ${item.chunks} 块` : ""}
                          </span>
                        </div>
                        <span className="import-status">{statusLabel(item.status)}</span>
                      </div>
                      <div className="progress-track tiny">
                        <span
                          style={{
                            width: `${Math.round(
                              (item.progress || (item.status === "done" || item.status === "duplicate" ? 1 : 0.04)) * 100,
                            )}%`,
                          }}
                        />
                      </div>
                      <p>{item.message}</p>
                    </div>
                  ))}
                </div>
              ) : null}

              {lastImport ? (
                <div className="import-summary">
                  <span className="summary-title">本次导入</span>
                  <span>{lastImport.imported} 成功</span>
                  <span>{lastImport.duplicates} 跳过</span>
                  <span>{lastImport.errors} 失败</span>
                  <span>{formatNumber(lastImport.chunks)} 块</span>
                  <span>向量化 {formatMs(lastImport.embeddingMs)}</span>
                  <span>刷新 {formatMs(lastImport.refreshMs)}</span>
                  <span className={lastImport.indexVerified ? "ok" : "warn"}>
                    {lastImport.indexVerified ? "新内容已可检索" : "索引刷新未确认"}
                  </span>
                </div>
              ) : null}
            </section>

            <section className="panel docs-panel">
              <div className="panel-heading">
                <div>
                  <div className="eyebrow">COLLECTION · {activeKb?.collectionName ?? "—"}</div>
                  <h2>{activeKb?.name ?? "知识库"}</h2>
                </div>
                <div className="panel-heading-actions">
                  <button className="icon-button soft" onClick={refreshDocs} title="刷新文档列表">
                    <RefreshIcon />
                  </button>
                  {activeKb ? (
                    <>
                      <button className="text-button" onClick={() => void renameKb(activeKb)}>重命名</button>
                      <button className="text-button danger" onClick={() => void deleteKb(activeKb)}>删除</button>
                    </>
                  ) : null}
                </div>
              </div>
              <p className="panel-description">
                {activeKb?.description || "原文、元数据和 512 维向量保存在这个 seekdb collection 中。"}
              </p>
              <div className="doc-list">
                {docsLoading ? <div className="skeleton-block small" /> : null}
                {!docsLoading && !docs.length ? (
                  <div className="empty-docs">
                    <LayersIcon />
                    <strong>还没有文档</strong>
                    <span>导入笔记或点击“载入示例语料”，开始构建你的本地知识库。</span>
                  </div>
                ) : null}
                {docs.map((doc) => (
                  <div className="doc-row" key={doc.id}>
                    <button
                      className="doc-open"
                      onClick={() => setDocModal({ documentId: doc.id, focusChunkIndex: null })}
                    >
                      <span className="doc-icon"><FileIcon /></span>
                      <span className="doc-copy">
                        <strong>{doc.title}</strong>
                        <span>
                          {doc.sourceName} · {doc.chunkCount} 块 · {formatDate(doc.importedAt)}
                        </span>
                      </span>
                    </button>
                    <span className={`doc-badge ${doc.mime.startsWith("text/") ? "text" : "file"}`}>
                      {doc.mime.split("/").pop()?.slice(0, 8) ?? "text"}
                    </span>
                    <button
                      className="icon-button doc-delete"
                      onClick={() => void deleteDocument(doc)}
                      aria-label={`删除 ${doc.title}`}
                    >
                      <TrashIcon />
                    </button>
                  </div>
                ))}
              </div>
            </section>
          </div>

          {searchError ? <div className="callout callout-error">{searchError}</div> : null}

          {searching ? (
            <div className="results-loading">
              <span className="spinner dark" />
              <div>
                <strong>正在本地生成查询向量</strong>
                <span>随后由 seekdb 执行混合检索</span>
              </div>
            </div>
          ) : null}

          {!searching && searchMeta ? (
            <div className="search-telemetry">
              <span className="telemetry-primary">
                <span className="status-dot" />
                端到端 {formatMs(searchMeta.endToEndMs)}
              </span>
              <span>查询向量化 {formatMs(searchMeta.embeddingMs)}</span>
              <span>seekdb 检索 {formatMs(searchMeta.seekdbMs)}</span>
              <span>服务端 {formatMs(searchMeta.serverMs)}</span>
              <span>{searchMeta.rank === "rrf" ? "DBMS_HYBRID_SEARCH · RRF" : "HNSW · cosine"}</span>
              {searchMeta.fulltextQuery ? (
                <span className="mono fulltext-query">FTS: {truncate(searchMeta.fulltextQuery, 40)}</span>
              ) : null}
            </div>
          ) : null}

          <ResultList
            hits={results}
            terms={terms}
            rank={searchMeta?.rank ?? "none"}
            timings={searchMeta ? { seekdbMs: searchMeta.seekdbMs, totalMs: searchMeta.serverMs } : null}
            onOpen={openDocument}
          />

          {!searching && searched && searchMeta && !results.length ? (
            <div className="empty-results">
              <SearchIcon />
              <strong>没有找到相关内容</strong>
              <span>试试更短的关键词，或先导入包含该主题的文档。</span>
            </div>
          ) : null}

          {!searched && !searching ? (
            <section className="capability-grid">
              <div>
                <span className="capability-icon"><SparkIcon /></span>
                <strong>本地量化模型</strong>
                <p>BGE-small-zh-v1.5 · INT8 22.8 MiB / FP16 45.3 MiB，随应用分发，浏览器内推理。</p>
              </div>
              <div>
                <span className="capability-icon"><DatabaseIcon /></span>
                <strong>数据库内融合</strong>
                <p>全文 query_string 与 HNSW 向量检索在 seekdb 内部用 RRF 合并，应用不自行拼合。</p>
              </div>
              <div>
                <span className="capability-icon"><ShieldIcon /></span>
                <strong>数据留在本机</strong>
                <p>服务只监听 127.0.0.1；原文、向量、元数据与索引均由嵌入式 seekdb 持久化。</p>
              </div>
            </section>
          ) : null}

          <footer className="page-footer">
            <span>StepKnow · 阶跃星辰 × seekdb 2026 生态赛</span>
            <span>模型：BAAI/bge-small-zh-v1.5 · MIT · 运行时 Transformers.js</span>
          </footer>
        </main>
      </div>

      <Modal
        open={createOpen}
        title="新建知识库"
        eyebrow="COLLECTION"
        onClose={() => setCreateOpen(false)}
      >
        <form className="stack-form" onSubmit={(event) => void handleCreateKb(event)}>
          <label>
            <span>名称</span>
            <input
              value={newKbName}
              onChange={(event) => setNewKbName(event.target.value)}
              placeholder="例如：seekdb 产品笔记"
              maxLength={80}
              autoFocus
            />
          </label>
          <label>
            <span>描述（可选）</span>
            <textarea
              value={newKbDescription}
              onChange={(event) => setNewKbDescription(event.target.value)}
              placeholder="这个知识库收集什么内容？"
              rows={3}
              maxLength={500}
            />
          </label>
          <div className="form-actions">
            <button type="button" className="ghost-button" onClick={() => setCreateOpen(false)}>
              取消
            </button>
            <button className="primary-button" type="submit" disabled={creatingKb || !newKbName.trim()}>
              {creatingKb ? <span className="spinner" /> : <PlusIcon />} 创建
            </button>
          </div>
        </form>
      </Modal>

      <Modal
        open={pasteOpen}
        title="粘贴文本"
        eyebrow="QUICK INGEST"
        onClose={() => setPasteOpen(false)}
      >
        <form className="stack-form" onSubmit={(event) => void handlePaste(event)}>
          <label>
            <span>标题</span>
            <input
              value={pasteTitle}
              onChange={(event) => setPasteTitle(event.target.value)}
              placeholder="笔记标题"
              maxLength={120}
            />
          </label>
          <label>
            <span>正文</span>
            <textarea
              value={pasteBody}
              onChange={(event) => setPasteBody(event.target.value)}
              placeholder="粘贴需要检索的文本…"
              rows={12}
              maxLength={200000}
              autoFocus
            />
          </label>
          <div className="form-actions">
            <button type="button" className="ghost-button" onClick={() => setPasteOpen(false)}>
              取消
            </button>
            <button className="primary-button" type="submit" disabled={!pasteBody.trim() || importing}>
              <UploadIcon /> 向量化并写入
            </button>
          </div>
        </form>
      </Modal>

      <DocumentModal
        open={Boolean(docModal.documentId)}
        kbId={activeId}
        documentId={docModal.documentId}
        focusChunkIndex={docModal.focusChunkIndex}
        initial={docModal.initial}
        onClose={() => setDocModal({ documentId: null, focusChunkIndex: null })}
      />

      <Modal
        open={diagnosticsOpen}
        title="运行状态与可复现记录"
        eyebrow="RUNTIME DIAGNOSTICS"
        onClose={() => setDiagnosticsOpen(false)}
        wide
      >
        <div className="diagnostics-grid">
          <div className="diag-card">
            <span>推理后端</span>
            <strong>{engineInfo ? backendCopy : engineStatus}</strong>
            <small>{engineInfo?.adapter ?? engineProgress?.message ?? "—"}</small>
          </div>
          <div className="diag-card">
            <span>模型加载</span>
            <strong>{formatMs(engineInfo?.loadMs)}</strong>
            <small>BGE-small-zh-v1.5 · {engineInfo?.dtype.toUpperCase() ?? "—"}</small>
          </div>
          <div className="diag-card">
            <span>seekdb</span>
            <strong>{health?.seekdb.version ?? "—"}</strong>
            <small>{health?.seekdb.engine ?? "embedded"}</small>
          </div>
          <div className="diag-card">
            <span>本次查询</span>
            <strong>{formatMs(searchMeta?.endToEndMs)}</strong>
            <small>端到端 · {searchMeta ? `${searchMeta.rank.toUpperCase()} / ${searchMeta.inferenceBackend?.toUpperCase() ?? ""} ${searchMeta.candidateK} 候选` : "尚未检索"}</small>
          </div>
        </div>
        {engineInfo?.fallbackReason ? (
          <div className="callout callout-warning">后端选择说明：{engineInfo.fallbackReason}</div>
        ) : null}
        <div className="diagnostics-section">
          <h3>固定测试配置</h3>
          <div className="kv-grid">
            <span>设备</span><strong>{navigator.hardwareConcurrency} 逻辑核心 · {navigator.userAgent.includes("Windows") ? "Windows" : navigator.platform}</strong>
            <span>浏览器</span><strong>{navigator.userAgent.match(/(Chrome|Edg)\/[\d.]+/)?.[0] ?? navigator.userAgent}</strong>
            <span>模型</span><strong>xenova ONNX · {engineInfo?.dtype.toUpperCase() ?? "INT8"}</strong>
            <span>数据库</span><strong>seekdb embedded · IK + HNSW(cosine)</strong>
            <span>数据规模</span><strong>{formatNumber(docs.length)} 文档 / {formatNumber(activeKb?.chunkCount ?? 0)} 分块</strong>
            <span>最近导入</span><strong>{lastImport ? `${Math.round(lastImport.totalMs ?? 0)} ms · 向量化 ${formatMs(lastImport.embeddingMs)} · 刷新 ${formatMs(lastImport.refreshMs)}` : "—"}</strong>
            <span>向量化吞吐</span><strong>{lastImport && lastImport.embeddingMs > 0 ? `${formatNumber(Math.round((lastImport.embeddingChars / lastImport.embeddingMs) * 1000))} 字符/秒` : "—"}</strong>
            <span>最近检索</span><strong>{searchMeta ? `E2E ${formatMs(searchMeta.endToEndMs)} · seekdb ${formatMs(searchMeta.seekdbMs)}` : "—"}</strong>
            <span>索引可见性</span><strong>{lastImport?.indexVerified == null ? "—" : lastImport.indexVerified ? "已确认" : "未确认"}</strong>
          </div>
        </div>
        <div className="diagnostics-section">
          <div className="diagnostics-heading-row">
            <h3>批处理基准</h3>
            <button className="ghost-button" onClick={() => void runBatchBenchmark()} disabled={batchBenchRunning || engineStatus !== "ready"}>
              {batchBenchRunning ? <span className="spinner dark" /> : <CpuIcon />}
              {batchBenchRunning ? "测试中" : "运行 16 段基准"}
            </button>
          </div>
          {batchBench ? (
            <>
              <table className="mini-table">
                <thead>
                  <tr><th>批大小</th><th>总耗时</th><th>段/秒</th><th>字符/秒</th></tr>
                </thead>
                <tbody>
                  {batchBench.rows.map((row) => (
                    <tr key={row.batchSize}>
                      <td>{row.batchSize}</td>
                      <td>{formatMs(row.totalMs)}</td>
                      <td>{formatNumber(row.itemsPerSecond)}</td>
                      <td>{formatNumber(row.charsPerSecond)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="fine-print">
                当前 {batchBench.backend.toUpperCase()} · {batchBench.dtype.toUpperCase()}，同一组 16 段固定文本；
                数字来自本页实际推理，不做服务端回放。
              </p>
            </>
          ) : (
            <p className="fine-print">用批大小 1 / 8 / 16 对同一组 16 段文本计时，观察固定调用开销与吞吐变化。</p>
          )}
        </div>
        <div className="diagnostics-section">
          <h3>模型体积</h3>
          <table className="mini-table">
            <thead>
              <tr><th>精度</th><th>文件</th><th>体积</th><th>相对 FP32</th></tr>
            </thead>
            <tbody>
              <tr><td>FP32</td><td>model.onnx</td><td>90.46 MiB</td><td>1.00×</td></tr>
              <tr><td>FP16</td><td>model_fp16.onnx</td><td>45.30 MiB</td><td>2.00× 更小</td></tr>
              <tr><td>INT8</td><td>model_int8.onnx</td><td>22.80 MiB</td><td>3.97× 更小</td></tr>
            </tbody>
          </table>
          <p className="fine-print">
            INT8 为 ONNX Runtime 动态量化（per-channel，QInt8）；来源 BAAI/bge-small-zh-v1.5，
            ONNX 权重由 Xenova 转换。检索质量与端到端数据见仓库 <code>TECHNICAL_NOTE.md</code>。
          </p>
        </div>
        <div className="form-actions">
          <a className="ghost-button" href="/TECHNICAL_NOTE.md" target="_blank" rel="noreferrer">
            打开技术说明
          </a>
          <button className="primary-button" onClick={exportDiagnostics}>
            导出运行记录 JSON
          </button>
        </div>
      </Modal>

      {toast ? (
        <div className={`toast toast-${toast.kind}`} role="status">
          <span className="status-dot" />
          {toast.text}
        </div>
      ) : null}
    </div>
  );
}