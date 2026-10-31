import express from "express";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  ApiError,
  EMBEDDING_DIMENSION,
  MODEL_ID,
  MODEL_REVISION,
  makeStoreFromEnv,
} from "./store.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..");
const DIST = path.join(ROOT, "dist");
const PORT = Number(process.env.PORT || 8787);
const HOST = process.env.HOST || "127.0.0.1";
const store = makeStoreFromEnv();

const asyncRoute = (handler) => (req, res, next) => {
  Promise.resolve(handler(req, res, next)).catch(next);
};

const app = express();
app.disable("x-powered-by");
app.use((req, res, next) => {
  res.setHeader("Cross-Origin-Opener-Policy", "same-origin");
  res.setHeader("Cross-Origin-Embedder-Policy", "require-corp");
  res.setHeader("Cross-Origin-Resource-Policy", "same-origin");
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Referrer-Policy", "no-referrer");
  next();
});
app.use(express.json({ limit: "32mb" }));

const api = express.Router();

api.get(
  "/health",
  asyncRoute(async (_req, res) => {
    res.json({
      ok: true,
      service: "stepfun-powercontext-kb",
      seekdb: {
        engine: "seekdb-js embedded",
        version: store.version,
        database: store.dbName,
        path: store.dbPath,
        fulltextAnalyzer: "ik (smart)",
        vectorIndex: { type: "HNSW", distance: "cosine", dimension: EMBEDDING_DIMENSION },
      },
      model: {
        id: MODEL_ID,
        revision: MODEL_REVISION,
        dimension: EMBEDDING_DIMENSION,
        runtime: "@huggingface/transformers",
        execution: "browser-local (WebGPU preferred, WASM fallback)",
        variants: { int8: "model_int8.onnx", fp16: "model_fp16.onnx" },
      },
      now: Date.now(),
    });
  }),
);

api.get(
  "/kbs",
  asyncRoute(async (_req, res) => {
    res.json({ kbs: await store.listKbs() });
  }),
);

api.post(
  "/kbs",
  asyncRoute(async (req, res) => {
    const kb = await store.createKb({
      name: req.body?.name,
      description: req.body?.description,
    });
    res.status(201).json({ kb });
  }),
);

api.get(
  "/kbs/:kbId",
  asyncRoute(async (req, res) => {
    const kb = await store.requireKb(req.params.kbId);
    res.json({ kb });
  }),
);

api.patch(
  "/kbs/:kbId",
  asyncRoute(async (req, res) => {
    const kb = await store.updateKb(req.params.kbId, {
      name: req.body?.name,
      description: req.body?.description,
    });
    res.json({ kb });
  }),
);

api.delete(
  "/kbs/:kbId",
  asyncRoute(async (req, res) => {
    const result = await store.deleteKb(req.params.kbId);
    res.json(result);
  }),
);

api.get(
  "/kbs/:kbId/documents",
  asyncRoute(async (req, res) => {
    const documents = await store.listDocuments(req.params.kbId, {
      limit: req.query.limit,
      offset: req.query.offset,
    });
    res.json({ documents });
  }),
);

api.post(
  "/kbs/:kbId/documents/import",
  asyncRoute(async (req, res) => {
    const result = await store.importDocuments(
      req.params.kbId,
      req.body?.documents,
    );
    res.json(result);
  }),
);

api.get(
  "/kbs/:kbId/documents/:documentId",
  asyncRoute(async (req, res) => {
    const document = await store.getDocument(req.params.kbId, req.params.documentId);
    res.json({ document });
  }),
);

api.delete(
  "/kbs/:kbId/documents/:documentId",
  asyncRoute(async (req, res) => {
    const result = await store.deleteDocument(req.params.kbId, req.params.documentId);
    res.json(result);
  }),
);

api.post(
  "/kbs/:kbId/search",
  asyncRoute(async (req, res) => {
    const result = await store.search(req.params.kbId, {
      query: req.body?.query,
      keyword: req.body?.keyword,
      embedding: req.body?.embedding,
      topK: req.body?.topK,
      mode: req.body?.mode,
    });
    res.json({
      ...result,
      client: {
        inferenceBackend: String(req.body?.client?.inferenceBackend ?? "unknown").slice(0, 32),
        modelDtype: String(req.body?.client?.modelDtype ?? "unknown").slice(0, 16),
        queryEmbeddingMs: Number(req.body?.client?.queryEmbeddingMs) || null,
      },
    });
  }),
);

api.get(
  "/kbs/:kbId/stats",
  asyncRoute(async (req, res) => {
    res.json(await store.stats(req.params.kbId));
  }),
);

api.post(
  "/sessions/:sessionId",
  asyncRoute(async (req, res) => {
    const session = await store.saveSession({
      sessionId: req.params.sessionId,
      activeKbId: req.body?.activeKbId,
      lastQuery: req.body?.lastQuery,
      inferenceBackend: req.body?.inferenceBackend,
    });
    res.json({ session });
  }),
);

api.get(
  "/sessions/:sessionId",
  asyncRoute(async (req, res) => {
    res.json({ session: await store.getSession(req.params.sessionId) });
  }),
);

app.use("/api", api);

if (fs.existsSync(DIST)) {
  app.use(
    express.static(DIST, {
      maxAge: "1h",
      setHeaders(res, filePath) {
        if (/\.(onnx|wasm|woff2?)$/.test(filePath)) {
          res.setHeader("Cache-Control", "public, max-age=31536000, immutable");
        }
        if (filePath.endsWith(".mjs")) {
          res.setHeader("Content-Type", "text/javascript; charset=utf-8");
        }
      },
    }),
  );
  app.use((req, res, next) => {
    if (req.path.startsWith("/api/")) return next();
    res.sendFile(path.join(DIST, "index.html"));
  });
} else {
  app.get("/", (_req, res) => {
    res
      .status(200)
      .type("text/plain")
      .send(
        "StepKnow API is running. Run `npm run dev` for the Vite UI, or `npm run build` then `npm start`.",
      );
  });
}

app.use((req, res) => {
  res.status(404).json({ error: { code: "NOT_FOUND", message: "接口不存在" } });
});

app.use((error, _req, res, _next) => {
  const status = Number(error?.status) || 500;
  if (status >= 500) {
    console.error("[stepfun] request failed:", error);
  }
  res.status(status).json({
    error: {
      code: error?.code || "INTERNAL_ERROR",
      message: error?.message || "服务器内部错误",
      details: error?.details,
    },
  });
});

async function main() {
  console.log("[stepfun] initializing embedded seekdb...");
  console.log(`[stepfun] data directory: ${store.dataDir}`);
  const t0 = performance.now();
  await store.init();
  console.log(
    `[stepfun] seekdb ready (${store.version}) in ${Math.round(performance.now() - t0)} ms`,
  );
  const server = app.listen(PORT, HOST, () => {
    console.log(`[stepfun] app: http://${HOST}:${PORT}`);
    if (!fs.existsSync(DIST)) {
      console.log("[stepfun] dist/ not found: use `npm run dev` or `npm run build` first");
    }
  });

  let closing = false;
  const shutdown = async (signal) => {
    if (closing) return;
    closing = true;
    console.log(`[stepfun] ${signal} received, shutting down`);
    server.close();
    await store.close().catch(() => {});
    // Embedded seekdb keeps native worker threads alive; exit explicitly after
    // the HTTP listener and database connection are closed.
    setTimeout(() => process.exit(0), 50);
  };
  process.on("SIGINT", () => shutdown("SIGINT"));
  process.on("SIGTERM", () => shutdown("SIGTERM"));
}

main().catch((error) => {
  console.error("[stepfun] startup failed:", error);
  process.exit(1);
});

export { app, store };