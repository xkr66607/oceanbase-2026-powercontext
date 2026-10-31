import { env, pipeline } from "@huggingface/transformers";

export const MODEL_ID = "Xenova/bge-small-zh-v1.5";
export const MODEL_LABEL = "BGE-small-zh-v1.5";
export const MODEL_DIMENSION = 512;
export const QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章：";

export type InferenceBackend = "webgpu" | "wasm";
export type ModelDtype = "fp16" | "int8";
export type BackendPreference = "auto" | "webgpu" | "wasm";

export interface LoadProgress {
  stage: "configure" | "download" | "compile" | "warmup" | "ready";
  message: string;
  file?: string;
  loaded?: number;
  total?: number;
  percent?: number;
}

export interface EmbeddingEngine {
  readonly backend: InferenceBackend;
  readonly dtype: ModelDtype;
  readonly loadMs: number;
  readonly fallbackReason: string | null;
  readonly adapter: string | null;
  readonly batchSize: number;
  embedDocuments(
    texts: string[],
    options?: { onProgress?: (done: number, total: number) => void; batchSize?: number },
  ): Promise<{ vectors: number[][]; totalMs: number; chars: number; batches: number }>;
  embedQuery(text: string): Promise<{ vector: number[]; ms: number }>;
  dispose(): Promise<void>;
}

interface WebGpuSupport {
  available: boolean;
  adapter: string | null;
  reason: string | null;
}

export async function detectWebGpu(): Promise<WebGpuSupport> {
  if (typeof navigator === "undefined" || !("gpu" in navigator) || !navigator.gpu) {
    return { available: false, adapter: null, reason: "当前浏览器未暴露 navigator.gpu" };
  }
  try {
    const gpu = navigator.gpu as unknown as {
      requestAdapter?: (options?: { powerPreference?: string }) => Promise<unknown>;
    };
    if (typeof gpu.requestAdapter !== "function") {
      return { available: false, adapter: null, reason: "当前浏览器未实现 WebGPU 适配器接口" };
    }
    const adapter = (await gpu.requestAdapter({
      powerPreference: "high-performance",
    })) as {
      info?: { vendor?: string; architecture?: string; description?: string };
    } | null;
    if (!adapter) {
      return { available: false, adapter: null, reason: "未找到可用的 WebGPU 适配器" };
    }
    let label = "WebGPU adapter";
    try {
      const info = adapter.info;
      if (info) {
        label = [info.vendor, info.architecture, info.description]
          .filter(Boolean)
          .join(" / ") || label;
      }
    } catch {
      /* adapter info is optional */
    }
    return { available: true, adapter: label, reason: null };
  } catch (error) {
    return {
      available: false,
      adapter: null,
      reason: `WebGPU 适配器请求失败：${String((error as Error)?.message ?? error)}`,
    };
  }
}

function configureTransformers() {
  const base = new URL(".", document.baseURI);
  env.allowRemoteModels = false;
  env.allowLocalModels = true;
  env.localModelPath = new URL("models/", base).href;
  env.useBrowserCache = true;
  env.backends.onnx.logLevel = "error";
  const onnx = (env as unknown as { backends?: { onnx?: Record<string, unknown> } }).backends?.onnx as
    | { wasm?: Record<string, unknown> }
    | undefined;
  if (onnx?.wasm) {
    onnx.wasm.wasmPaths = new URL("ort/", base).href;
    onnx.wasm.proxy = false;
    const cores = typeof navigator !== "undefined" ? navigator.hardwareConcurrency || 1 : 1;
    onnx.wasm.numThreads = globalThis.crossOriginIsolated ? Math.min(4, Math.max(1, cores)) : 1;
  }
}

async function loadCandidate(
  device: InferenceBackend,
  dtype: ModelDtype,
  onProgress: (progress: LoadProgress) => void,
): Promise<any> {
  const extractor = await (pipeline as any)("feature-extraction", MODEL_ID, {
    device,
    dtype,
    progress_callback: (event: any) => {
      if (event?.status === "progress") {
        const percent =
          typeof event.progress === "number"
            ? Math.round(event.progress)
            : event.total
              ? Math.round((event.loaded / event.total) * 100)
              : undefined;
        onProgress({
          stage: "download",
          message: `加载 ${event.file ?? "模型文件"}`,
          file: event.file,
          loaded: event.loaded,
          total: event.total,
          percent,
        });
      } else if (event?.status === "initiate") {
        onProgress({ stage: "download", message: `准备 ${event.file ?? "模型"}`, file: event.file });
      } else if (event?.status === "done") {
        onProgress({ stage: "compile", message: `已就绪 ${event.file ?? ""}`.trim(), file: event.file });
      }
    },
  });
  onProgress({ stage: "compile", message: `初始化 ${device.toUpperCase()} 推理会话` });
  const result = await extractor(["预热：知识库检索"], {
    pooling: "cls",
    normalize: true,
  });
  const dims = result?.dims?.[1];
  if (dims !== MODEL_DIMENSION) {
    throw new Error(`模型输出维度 ${dims ?? "未知"}，期望 ${MODEL_DIMENSION}`);
  }
  onProgress({ stage: "ready", message: `${device.toUpperCase()} · ${dtype.toUpperCase()} 已就绪` });
  return extractor;
}

export async function createEmbeddingEngine(options: {
  preference?: BackendPreference;
  onProgress?: (progress: LoadProgress) => void;
} = {}): Promise<EmbeddingEngine> {
  const preference = options.preference ?? "auto";
  const onProgress = options.onProgress ?? (() => {});
  configureTransformers();
  onProgress({ stage: "configure", message: "配置本地模型路径与推理后端" });
  const started = performance.now();
  const gpu = await detectWebGpu();
  const candidates: Array<{ device: InferenceBackend; dtype: ModelDtype }> = [];
  if (preference !== "wasm" && gpu.available) {
    candidates.push({ device: "webgpu", dtype: "fp16" });
    candidates.push({ device: "webgpu", dtype: "int8" });
  }
  candidates.push({ device: "wasm", dtype: "int8" });

  let lastError: Error | null = null;
  const fallbackReasons: string[] = [];
  for (const candidate of candidates) {
    try {
      const extractor = await loadCandidate(candidate.device, candidate.dtype, onProgress);
      const fallbackReason =
        fallbackReasons.length > 0
          ? fallbackReasons.join("；")
          : !gpu.available && preference !== "wasm"
            ? gpu.reason
            : null;
      const batchSize = candidate.device === "webgpu" ? 16 : 8;
      return {
        backend: candidate.device,
        dtype: candidate.dtype,
        loadMs: Math.round(performance.now() - started),
        fallbackReason,
        adapter: gpu.adapter,
        batchSize,
        async embedDocuments(texts, embedOptions = {}) {
          const batchSize = embedOptions.batchSize ?? (candidate.device === "webgpu" ? 16 : 8);
          const vectors: number[][] = [];
          const startedAt = performance.now();
          let batches = 0;
          for (let offset = 0; offset < texts.length; offset += batchSize) {
            const batch = texts.slice(offset, offset + batchSize);
            const output = await extractor(batch, { pooling: "cls", normalize: true });
            const rows = output.tolist() as number[][];
            vectors.push(...rows);
            batches += 1;
            embedOptions.onProgress?.(Math.min(texts.length, offset + batch.length), texts.length);
          }
          return {
            vectors,
            totalMs: Math.round(performance.now() - startedAt),
            chars: texts.reduce((sum, text) => sum + text.length, 0),
            batches,
          };
        },
        async embedQuery(text) {
          const queryStart = performance.now();
          const output = await extractor([`${QUERY_PREFIX}${text}`], {
            pooling: "cls",
            normalize: true,
          });
          const [vector] = output.tolist() as number[][];
          return {
            vector,
            ms: Math.round((performance.now() - queryStart) * 10) / 10,
          };
        },
        async dispose() {
          await extractor.dispose?.();
        },
      };
    } catch (error) {
      const message = String((error as Error)?.message ?? error);
      lastError = error as Error;
      fallbackReasons.push(
        `${candidate.device.toUpperCase()} ${candidate.dtype.toUpperCase()} 初始化失败：${message}`,
      );
      onProgress({
        stage: "configure",
        message: `回退：${candidate.device.toUpperCase()} ${candidate.dtype.toUpperCase()} 不可用`,
      });
    }
  }
  throw new Error(
    `本地推理引擎初始化失败。${fallbackReasons.join("；")}` || String(lastError),
  );
}