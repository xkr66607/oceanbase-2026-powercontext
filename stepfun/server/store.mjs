import { createHash, randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import {
  FulltextIndexConfig,
  Schema,
  SeekdbAdminClient,
  SeekdbClient,
  VectorIndexConfig,
} from "seekdb";

export const EMBEDDING_DIMENSION = 512;
export const MODEL_ID = "Xenova/bge-small-zh-v1.5";
export const MODEL_REVISION = "75c43b069aac4d136ba6bc1122f995fedcfd2781";

const DEFAULT_DB_NAME = "stepfun";
const SCHEMA_VERSION = 1;
const COLLECTION_PREFIX = "kb_";
const MAX_DOCUMENT_CHARS = 600_000;

export class ApiError extends Error {
  constructor(status, code, message, details) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

const now = () => Date.now();
const asNumber = (value) => {
  const n = typeof value === "bigint" ? Number(value) : Number(value ?? 0);
  return Number.isFinite(n) ? n : 0;
};
const asText = (value) => (value == null ? "" : String(value));
const clampInt = (value, min, max, fallback) => {
  const n = Number.parseInt(String(value ?? ""), 10);
  if (!Number.isFinite(n)) return fallback;
  return Math.min(max, Math.max(min, n));
};

export function collectionNameFor(kbId) {
  if (!/^[a-z0-9]{8,24}$/.test(kbId)) {
    throw new ApiError(400, "INVALID_KB_ID", "非法知识库 ID");
  }
  return `${COLLECTION_PREFIX}${kbId}`;
}

function normaliseKbRow(row) {
  const docCount = asNumber(row.doc_count);
  const chunkCount = asNumber(row.chunk_count);
  return {
    id: asText(row.id),
    name: asText(row.name),
    description: asText(row.description),
    modelId: asText(row.model_id),
    dimension: asNumber(row.dimension),
    schemaVersion: asNumber(row.schema_version),
    docCount,
    chunkCount,
    createdAt: asNumber(row.created_at),
    updatedAt: asNumber(row.updated_at),
    collectionName: collectionNameFor(asText(row.id)),
  };
}

function normaliseDocRow(row) {
  return {
    id: asText(row.id),
    kbId: asText(row.kb_id),
    title: asText(row.title),
    sourceName: asText(row.source_name),
    mime: asText(row.mime),
    sizeBytes: asNumber(row.size_bytes),
    chunkCount: asNumber(row.chunk_count),
    contentHash: asText(row.content_hash),
    importedAt: asNumber(row.imported_at),
    updatedAt: asNumber(row.updated_at),
  };
}

export class KnowledgeStore {
  constructor({ dataDir, dbName = DEFAULT_DB_NAME } = {}) {
    if (!dataDir) throw new Error("dataDir is required");
    this.dataDir = path.resolve(dataDir);
    this.dbName = dbName;
    this.dbPath = path.join(this.dataDir, "seekdb");
    this.client = null;
    this.version = "unknown";
    this.initialised = false;
    this.initPromise = null;
    this.collectionCache = new Map();
    this.collectionLocks = new Map();
  }

  async init() {
    if (this.initialised) return this;
    if (this.initPromise) return this.initPromise;
    this.initPromise = this.#init().catch((error) => {
      this.initPromise = null;
      throw error;
    });
    return this.initPromise;
  }

  async #init() {
    fs.mkdirSync(this.dataDir, { recursive: true });
    this.#recoverStaleEngineLock();
    await this.#ensureDatabase();
    this.client = new SeekdbClient({
      path: this.dbPath,
      database: this.dbName,
    });
    await this.#probeVersion();
    await this.#ensureTables();
    await this.#reconcileCounts();
    this.initialised = true;
    return this;
  }

  /**
   * seekdb writes a pid/socket pair under <db>/run. If the previous Node
   * process was killed before its native engine shut down, the next start can
   * report "database opened by another process". Remove the run files only
   * when the recorded pid is genuinely gone; never remove a live lock.
   */
  #recoverStaleEngineLock() {
    const runDir = path.join(this.dbPath, "run");
    const pidFile = path.join(runDir, "seekdb.pid");
    if (!fs.existsSync(pidFile)) return;
    let pid = 0;
    try {
      const match = fs.readFileSync(pidFile, "utf8").match(/\d+/);
      pid = match ? Number(match[0]) : 0;
    } catch {
      pid = 0;
    }
    let alive = false;
    if (pid > 0) {
      try {
        process.kill(pid, 0);
        alive = true;
      } catch (error) {
        alive = error?.code === "EPERM";
      }
    }
    if (alive) return;
    for (const file of ["seekdb.pid", "seekdb.clients", "sql.pipe", "sql.sock"]) {
      try {
        fs.rmSync(path.join(runDir, file), { force: true });
      } catch {
        // best effort; a live engine will still produce the original error
      }
    }
    console.warn(`[stepfun] removed stale seekdb run files (pid ${pid || "unknown"})`);
  }

  async #ensureDatabase() {
    const admin = new SeekdbAdminClient({ path: this.dbPath });
    try {
      const databases = await admin.listDatabases(200, 0);
      const exists = databases.some((db) => db.name === this.dbName);
      if (!exists) {
        try {
          await admin.createDatabase(this.dbName);
        } catch (error) {
          if (!/exist|duplicate/i.test(String(error?.message ?? ""))) throw error;
        }
      }
    } finally {
      await admin.close().catch(() => {});
    }
  }

  async #probeVersion() {
    try {
      const rows = await this.client.execute("SELECT VERSION() AS version");
      this.version = asText(rows?.[0]?.version) || "unknown";
    } catch {
      this.version = "unknown";
    }
  }

  async #ensureTables() {
    await this.client.execute(`
      CREATE TABLE IF NOT EXISTS stepfun_kbs (
        id VARCHAR(24) PRIMARY KEY,
        name VARCHAR(120) NOT NULL,
        description VARCHAR(1000) NOT NULL DEFAULT '',
        model_id VARCHAR(160) NOT NULL,
        dimension INT NOT NULL,
        schema_version INT NOT NULL,
        doc_count INT NOT NULL DEFAULT 0,
        chunk_count INT NOT NULL DEFAULT 0,
        created_at BIGINT NOT NULL,
        updated_at BIGINT NOT NULL
      )
    `);
    await this.client.execute(`
      CREATE TABLE IF NOT EXISTS stepfun_docs (
        id VARCHAR(80) PRIMARY KEY,
        kb_id VARCHAR(24) NOT NULL,
        title VARCHAR(500) NOT NULL,
        source_name VARCHAR(500) NOT NULL,
        mime VARCHAR(160) NOT NULL DEFAULT 'text/plain',
        size_bytes INT NOT NULL DEFAULT 0,
        chunk_count INT NOT NULL DEFAULT 0,
        content_hash VARCHAR(64) NOT NULL,
        content MEDIUMTEXT,
        imported_at BIGINT NOT NULL,
        updated_at BIGINT NOT NULL
      )
    `);
    await this.client.execute(`
      CREATE TABLE IF NOT EXISTS stepfun_sessions (
        session_id VARCHAR(64) PRIMARY KEY,
        active_kb_id VARCHAR(24),
        last_query VARCHAR(1000),
        inference_backend VARCHAR(32),
        updated_at BIGINT NOT NULL
      )
    `);
  }

  async #reconcileCounts() {
    const rows = await this.client.execute(
      "SELECT kb_id, COUNT(*) AS docs, COALESCE(SUM(chunk_count), 0) AS chunks FROM stepfun_docs GROUP BY kb_id",
    );
    const byKb = new Map(
      (rows ?? []).map((row) => [
        asText(row.kb_id),
        { docs: asNumber(row.docs), chunks: asNumber(row.chunks) },
      ]),
    );
    const kbs = await this.client.execute("SELECT id FROM stepfun_kbs");
    for (const row of kbs ?? []) {
      const id = asText(row.id);
      const count = byKb.get(id) ?? { docs: 0, chunks: 0 };
      await this.client.execute(
        "UPDATE stepfun_kbs SET doc_count = ?, chunk_count = ? WHERE id = ?",
        [count.docs, count.chunks, id],
      );
    }
  }

  async close() {
    if (this.client) {
      await this.client.close().catch(() => {});
      this.client = null;
    }
    this.initialised = false;
  }

  #assertReady() {
    if (!this.initialised || !this.client) {
      throw new ApiError(503, "DB_NOT_READY", "seekdb 尚未初始化完成");
    }
  }

  async #rows(sql, params = []) {
    this.#assertReady();
    return (await this.client.execute(sql, params)) ?? [];
  }

  #collectionSchema() {
    return new Schema({
      fulltextIndex: new FulltextIndexConfig("ik", { ik_mode: "smart" }),
      vectorIndex: new VectorIndexConfig({
        hnsw: { dimension: EMBEDDING_DIMENSION, distance: "cosine" },
        embeddingFunction: null,
      }),
    });
  }

  async #createCollection(kbId) {
    const name = collectionNameFor(kbId);
    const existing = this.collectionCache.get(name);
    if (existing) return existing;
    const client = this.client;
    if (!client) throw new ApiError(503, "DB_NOT_READY", "seekdb 尚未初始化完成");
    const collection = await client.createCollection({
      name,
      schema: this.#collectionSchema(),
    });
    this.collectionCache.set(name, collection);
    return collection;
  }

  async getCollection(kbId) {
    const name = collectionNameFor(kbId);
    const cached = this.collectionCache.get(name);
    if (cached) return cached;
    if (this.collectionLocks.has(name)) return this.collectionLocks.get(name);
    const task = (async () => {
      this.#assertReady();
      try {
        const collection = await this.client.getCollection({
          name,
          embeddingFunction: null,
        });
        this.collectionCache.set(name, collection);
        return collection;
      } catch (error) {
        const message = String(error?.message ?? error);
        if (!/not found|does not exist|no such|unknown collection/i.test(message)) {
          throw error;
        }
        // A registry row can survive an interrupted import; recreate the empty
        // collection and clear its document rows instead of leaving a broken KB.
        const kb = await this.getKb(kbId);
        if (!kb) throw new ApiError(404, "KB_NOT_FOUND", "知识库不存在");
        await this.client.execute("DELETE FROM stepfun_docs WHERE kb_id = ?", [kbId]);
        await this.client.execute(
          "UPDATE stepfun_kbs SET doc_count = 0, chunk_count = 0, updated_at = ? WHERE id = ?",
          [now(), kbId],
        );
        const collection = await this.#createCollection(kbId);
        return collection;
      } finally {
        this.collectionLocks.delete(name);
      }
    })();
    this.collectionLocks.set(name, task);
    return task;
  }

  async listKbs() {
    const rows = await this.#rows(
      "SELECT * FROM stepfun_kbs ORDER BY updated_at DESC, created_at DESC",
    );
    return rows.map(normaliseKbRow);
  }

  async getKb(kbId) {
    if (!kbId) return null;
    const rows = await this.#rows("SELECT * FROM stepfun_kbs WHERE id = ? LIMIT 1", [kbId]);
    return rows[0] ? normaliseKbRow(rows[0]) : null;
  }

  async requireKb(kbId) {
    const kb = await this.getKb(kbId);
    if (!kb) throw new ApiError(404, "KB_NOT_FOUND", "知识库不存在或已删除");
    return kb;
  }

  async createKb({ name, description = "" }) {
    const cleanName = String(name ?? "").trim();
    if (!cleanName) throw new ApiError(400, "INVALID_NAME", "请填写知识库名称");
    if (cleanName.length > 80) {
      throw new ApiError(400, "INVALID_NAME", "知识库名称不能超过 80 个字符");
    }
    const id = randomUUID().replace(/-/g, "").slice(0, 16);
    const timestamp = now();
    await this.#createCollection(id);
    try {
      await this.client.execute(
        `INSERT INTO stepfun_kbs
          (id, name, description, model_id, dimension, schema_version, doc_count, chunk_count, created_at, updated_at)
         VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?, ?)`,
        [
          id,
          cleanName,
          String(description ?? "").slice(0, 500),
          MODEL_ID,
          EMBEDDING_DIMENSION,
          SCHEMA_VERSION,
          timestamp,
          timestamp,
        ],
      );
    } catch (error) {
      await this.client.deleteCollection(collectionNameFor(id)).catch(() => {});
      throw error;
    }
    return this.requireKb(id);
  }

  async updateKb(kbId, { name, description }) {
    const kb = await this.requireKb(kbId);
    const nextName = name === undefined ? kb.name : String(name).trim();
    if (!nextName) throw new ApiError(400, "INVALID_NAME", "知识库名称不能为空");
    if (nextName.length > 80) {
      throw new ApiError(400, "INVALID_NAME", "知识库名称不能超过 80 个字符");
    }
    const nextDescription =
      description === undefined ? kb.description : String(description).slice(0, 500);
    await this.client.execute(
      "UPDATE stepfun_kbs SET name = ?, description = ?, updated_at = ? WHERE id = ?",
      [nextName, nextDescription, now(), kbId],
    );
    return this.requireKb(kbId);
  }

  async deleteKb(kbId) {
    const kb = await this.requireKb(kbId);
    await this.client.deleteCollection(kb.collectionName);
    await this.client.execute("DELETE FROM stepfun_docs WHERE kb_id = ?", [kbId]);
    await this.client.execute("DELETE FROM stepfun_kbs WHERE id = ?", [kbId]);
    await this.client.execute(
      "UPDATE stepfun_sessions SET active_kb_id = NULL WHERE active_kb_id = ?",
      [kbId],
    );
    this.collectionCache.delete(kb.collectionName);
    return { id: kb.id, deleted: true };
  }

  async listDocuments(kbId, { limit = 100, offset = 0 } = {}) {
    await this.requireKb(kbId);
    const safeLimit = clampInt(limit, 1, 200, 100);
    const safeOffset = clampInt(offset, 0, 1_000_000, 0);
    const rows = await this.#rows(
      `SELECT id, kb_id, title, source_name, mime, size_bytes, chunk_count, content_hash,
              imported_at, updated_at
         FROM stepfun_docs WHERE kb_id = ? ORDER BY imported_at DESC LIMIT ${safeLimit} OFFSET ${safeOffset}`,
      [kbId],
    );
    return rows.map(normaliseDocRow);
  }

  async getDocument(kbId, documentId) {
    await this.requireKb(kbId);
    const rows = await this.#rows(
      `SELECT * FROM stepfun_docs WHERE id = ? AND kb_id = ? LIMIT 1`,
      [documentId, kbId],
    );
    if (!rows[0]) throw new ApiError(404, "DOC_NOT_FOUND", "文档不存在");
    const row = rows[0];
    const collection = await this.getCollection(kbId);
    const chunks = await collection.get({
      where: { documentId },
      limit: 2000,
      include: ["documents", "metadatas"],
    });
    const items = [];
    for (let i = 0; i < chunks.ids.length; i += 1) {
      const meta = chunks.metadatas?.[i] ?? {};
      items.push({
        id: String(chunks.ids[i]),
        chunkIndex: asNumber(meta.chunkIndex),
        charStart: asNumber(meta.charStart),
        charEnd: asNumber(meta.charEnd),
        text: asText(chunks.documents?.[i]),
      });
    }
    items.sort((a, b) => a.chunkIndex - b.chunkIndex);
    return {
      ...normaliseDocRow(row),
      content: asText(row.content),
      chunks: items,
    };
  }

  async deleteDocument(kbId, documentId) {
    const doc = await this.getDocument(kbId, documentId);
    const collection = await this.getCollection(kbId);
    await collection.delete({ where: { documentId } });
    await this.client.execute("DELETE FROM stepfun_docs WHERE id = ? AND kb_id = ?", [
      documentId,
      kbId,
    ]);
    await this.#syncCounts(kbId);
    let refreshMs = null;
    let indexVerified = null;
    try {
      const t0 = performance.now();
      await collection.refresh_index();
      refreshMs = Math.round((performance.now() - t0) * 10) / 10;
      indexVerified = true;
    } catch (error) {
      indexVerified = false;
    }
    return {
      deleted: true,
      documentId: doc.id,
      timings: { refreshIndexMs: refreshMs },
      indexVerified,
    };
  }

  async #syncCounts(kbId) {
    const rows = await this.client.execute(
      "SELECT COUNT(*) AS docs, COALESCE(SUM(chunk_count), 0) AS chunks FROM stepfun_docs WHERE kb_id = ?",
      [kbId],
    );
    const docs = asNumber(rows?.[0]?.docs);
    const chunks = asNumber(rows?.[0]?.chunks);
    await this.client.execute(
      "UPDATE stepfun_kbs SET doc_count = ?, chunk_count = ?, updated_at = ? WHERE id = ?",
      [docs, chunks, now(), kbId],
    );
    return { docs, chunks };
  }

  #normaliseDocument(raw) {
    if (!raw || typeof raw !== "object") {
      throw new ApiError(400, "INVALID_DOCUMENT", "文档格式不正确");
    }
    const title = String(raw.title ?? "").trim().slice(0, 240);
    const sourceName = String(raw.sourceName ?? title ?? "未命名文档").trim().slice(0, 240);
    const mime = String(raw.mime ?? "text/plain").slice(0, 120);
    const content = String(raw.content ?? "");
    const contentHash = String(raw.contentHash ?? "");
    if (!title) throw new ApiError(400, "INVALID_DOCUMENT", "文档标题不能为空");
    if (!content.trim()) throw new ApiError(400, "INVALID_DOCUMENT", `${title} 内容为空`);
    if (content.length > MAX_DOCUMENT_CHARS) {
      throw new ApiError(
        413,
        "DOCUMENT_TOO_LARGE",
        `${title} 超过 ${MAX_DOCUMENT_CHARS.toLocaleString()} 字符上限`,
      );
    }
    if (!/^[a-f0-9]{64}$/i.test(contentHash)) {
      throw new ApiError(400, "INVALID_HASH", `${title} 缺少合法的 SHA-256 摘要`);
    }
    if (!Array.isArray(raw.chunks) || raw.chunks.length === 0) {
      throw new ApiError(400, "INVALID_CHUNKS", `${title} 没有可写入的分块`);
    }
    if (raw.chunks.length > 400) {
      throw new ApiError(400, "TOO_MANY_CHUNKS", `${title} 分块过多`);
    }
    const chunks = raw.chunks.map((chunk, index) => {
      const text = String(chunk?.text ?? "");
      const embedding = chunk?.embedding;
      const charStart = clampInt(chunk?.charStart, 0, content.length, 0);
      const charEnd = clampInt(chunk?.charEnd, charStart, content.length, content.length);
      if (!text.trim()) {
        throw new ApiError(400, "INVALID_CHUNKS", `${title} 第 ${index + 1} 个分块为空`);
      }
      if (!Array.isArray(embedding) || embedding.length !== EMBEDDING_DIMENSION) {
        throw new ApiError(
          400,
          "INVALID_EMBEDDING",
          `${title} 第 ${index + 1} 个分块向量维度应为 ${EMBEDDING_DIMENSION}`,
        );
      }
      const vector = embedding.map((value) => {
        if (typeof value !== "number" || !Number.isFinite(value)) {
          throw new ApiError(400, "INVALID_EMBEDDING", `${title} 分块向量包含非数值`);
        }
        return value;
      });
      return {
        text,
        embedding: vector,
        charStart,
        charEnd,
        index,
      };
    });
    return {
      title,
      sourceName,
      mime,
      content,
      contentHash: contentHash.toLowerCase(),
      sizeBytes: Math.max(0, clampInt(raw.sizeBytes, 0, 2_000_000_000, content.length)),
      chunks,
    };
  }

  async importDocuments(kbId, rawDocuments) {
    const kb = await this.requireKb(kbId);
    if (!Array.isArray(rawDocuments) || rawDocuments.length === 0) {
      throw new ApiError(400, "NO_DOCUMENTS", "没有待导入的文档");
    }
    if (rawDocuments.length > 20) {
      throw new ApiError(400, "TOO_MANY_DOCUMENTS", "单次最多导入 20 个文档");
    }
    const collection = await this.getCollection(kbId);
    const started = performance.now();
    const results = [];
    let needsRefresh = false;
    let firstEmbedding = null;

    for (const raw of rawDocuments) {
      const doc = this.#normaliseDocument(raw);
      const existing = await this.client.execute(
        "SELECT id, title FROM stepfun_docs WHERE kb_id = ? AND content_hash = ? LIMIT 1",
        [kbId, doc.contentHash],
      );
      if (existing?.[0]) {
        results.push({
          title: doc.title,
          status: "duplicate",
          documentId: asText(existing[0].id),
          existingTitle: asText(existing[0].title),
          chunks: 0,
        });
        continue;
      }

      const documentId = `doc_${createHash("sha256")
        .update(`${kbId}:${doc.contentHash}`)
        .digest("hex")
        .slice(0, 32)}`;
      const ids = doc.chunks.map((chunk) => `${documentId}:${chunk.index}`);
      const metadatas = doc.chunks.map((chunk) => ({
        documentId,
        kbId,
        chunkIndex: chunk.index,
        title: doc.title,
        sourceName: doc.sourceName,
        mime: doc.mime,
        charStart: chunk.charStart,
        charEnd: chunk.charEnd,
        contentHash: doc.contentHash,
      }));
      const documents = doc.chunks.map((chunk) => chunk.text);
      const embeddings = doc.chunks.map((chunk) => chunk.embedding);
      const insertStarted = performance.now();
      try {
        for (let offset = 0; offset < ids.length; offset += 24) {
          const end = Math.min(offset + 24, ids.length);
          await collection.upsert({
            ids: ids.slice(offset, end),
            documents: documents.slice(offset, end),
            metadatas: metadatas.slice(offset, end),
            embeddings: embeddings.slice(offset, end),
          });
        }
        const timestamp = now();
        await this.client.execute(
          `INSERT INTO stepfun_docs
            (id, kb_id, title, source_name, mime, size_bytes, chunk_count, content_hash, content, imported_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
          [
            documentId,
            kbId,
            doc.title,
            doc.sourceName,
            doc.mime,
            doc.sizeBytes,
            doc.chunks.length,
            doc.contentHash,
            doc.content,
            timestamp,
            timestamp,
          ],
        );
        needsRefresh = true;
        if (!firstEmbedding) firstEmbedding = doc.chunks[0].embedding;
        results.push({
          title: doc.title,
          status: "imported",
          documentId,
          chunks: doc.chunks.length,
          insertMs: Math.round((performance.now() - insertStarted) * 10) / 10,
        });
      } catch (error) {
        await collection.delete({ ids }).catch(() => {});
        await this.client
          .execute("DELETE FROM stepfun_docs WHERE id = ? AND kb_id = ?", [documentId, kbId])
          .catch(() => {});
        results.push({
          title: doc.title,
          status: "error",
          error: String(error?.message ?? error),
        });
      }
    }

    let refreshMs = null;
    let indexVerified = null;
    let verifyMs = null;
    if (needsRefresh) {
      try {
        const t0 = performance.now();
        await collection.refresh_index();
        refreshMs = Math.round((performance.now() - t0) * 10) / 10;
        if (firstEmbedding) {
          const verifyStart = performance.now();
          const probe = await collection.query({
            queryEmbeddings: [firstEmbedding],
            nResults: Math.min(20, await collection.count()),
          });
          indexVerified = (probe.ids?.[0] ?? []).some((id) =>
            results.some((r) => r.documentId && String(id).startsWith(`${r.documentId}:`)),
          );
          verifyMs = Math.round((performance.now() - verifyStart) * 10) / 10;
        }
      } catch (error) {
        indexVerified = false;
        results.push({
          title: "索引刷新",
          status: "warning",
          error: String(error?.message ?? error),
        });
      }
    }
    const counts = await this.#syncCounts(kbId);
    return {
      kb: { ...kb, ...counts },
      results,
      timings: {
        totalMs: Math.round((performance.now() - started) * 10) / 10,
        refreshIndexMs: refreshMs,
        verifyIndexMs: verifyMs,
      },
      indexVerified,
    };
  }

  #normaliseQueryVector(input) {
    if (!Array.isArray(input) || input.length !== EMBEDDING_DIMENSION) {
      throw new ApiError(
        400,
        "INVALID_QUERY_VECTOR",
        `查询向量维度应为 ${EMBEDDING_DIMENSION}`,
      );
    }
    const vector = input.map(Number);
    if (!vector.every(Number.isFinite)) {
      throw new ApiError(400, "INVALID_QUERY_VECTOR", "查询向量包含非数值");
    }
    const norm = Math.hypot(...vector);
    if (norm === 0) throw new ApiError(400, "INVALID_QUERY_VECTOR", "查询向量不能为零向量");
    return vector.map((value) => value / norm);
  }

  async search(kbId, { query, keyword, embedding, topK = 10, mode = "hybrid" }) {
    const kb = await this.requireKb(kbId);
    const cleanQuery = String(query ?? "").trim();
    if (!cleanQuery) throw new ApiError(400, "EMPTY_QUERY", "请输入查询内容");
    if (cleanQuery.length > 500) {
      throw new ApiError(400, "QUERY_TOO_LONG", "查询内容不能超过 500 个字符");
    }
    if (!["hybrid", "vector"].includes(mode)) {
      throw new ApiError(400, "INVALID_MODE", "不支持的检索模式");
    }
    const vector = this.#normaliseQueryVector(embedding);
    const collection = await this.getCollection(kbId);
    const count = await collection.count();
    if (count === 0) {
      return {
        kb,
        mode,
        results: [],
        timings: { seekdbMs: 0, totalMs: 0 },
        rank: "none",
        candidateK: 0,
        totalIndexedChunks: 0,
      };
    }
    const safeTopK = clampInt(topK, 1, 20, 10);
    const candidateK = Math.min(200, Math.max(30, safeTopK * 5));
    const keywordText = sanitiseFulltextQuery(keyword || cleanQuery);
    const started = performance.now();
    let result;
    let rank;
    if (mode === "vector" || !keywordText) {
      rank = "cosine";
      result = await collection.query({
        queryEmbeddings: [vector],
        nResults: safeTopK,
        include: ["documents", "metadatas", "distances"],
      });
    } else {
      rank = "rrf";
      result = await collection.hybridSearch({
        query: {
          whereDocument: { $contains: keywordText },
          nResults: candidateK,
        },
        knn: {
          queryEmbeddings: [vector],
          nResults: candidateK,
        },
        rank: { rrf: { rankWindowSize: 60, rankConstant: 60 } },
        nResults: safeTopK,
        include: ["documents", "metadatas"],
      });
    }
    const seekdbMs = Math.round((performance.now() - started) * 10) / 10;
    const ids = result.ids?.[0] ?? [];
    const distances = result.distances?.[0] ?? [];
    const documents = result.documents?.[0] ?? [];
    const metadatas = result.metadatas?.[0] ?? [];
    const items = ids.map((id, index) => {
      const meta = metadatas[index] ?? {};
      return {
        id: String(id),
        documentId: asText(meta.documentId),
        title: asText(meta.title),
        sourceName: asText(meta.sourceName),
        mime: asText(meta.mime),
        chunkIndex: asNumber(meta.chunkIndex),
        charStart: asNumber(meta.charStart),
        charEnd: asNumber(meta.charEnd),
        text: asText(documents[index]),
        score: distances[index] == null ? null : Number(distances[index]),
      };
    });
    return {
      kb,
      mode,
      rank,
      candidateK,
      totalIndexedChunks: count,
      results: items,
      timings: {
        seekdbMs,
        totalMs: Math.round((performance.now() - started) * 10) / 10,
      },
      fulltextQuery: keywordText,
    };
  }

  async saveSession({ sessionId, activeKbId = null, lastQuery = "", inferenceBackend = "" }) {
    const cleanId = String(sessionId ?? "").slice(0, 64);
    if (!/^[a-zA-Z0-9_-]{8,64}$/.test(cleanId)) {
      throw new ApiError(400, "INVALID_SESSION", "会话 ID 不合法");
    }
    await this.client.execute(
      `INSERT INTO stepfun_sessions (session_id, active_kb_id, last_query, inference_backend, updated_at)
       VALUES (?, ?, ?, ?, ?)
       ON DUPLICATE KEY UPDATE active_kb_id = VALUES(active_kb_id),
         last_query = VALUES(last_query), inference_backend = VALUES(inference_backend),
         updated_at = VALUES(updated_at)`,
      [
        cleanId,
        activeKbId || null,
        String(lastQuery ?? "").slice(0, 1000),
        String(inferenceBackend ?? "").slice(0, 32),
        now(),
      ],
    );
    return { sessionId: cleanId };
  }

  async getSession(sessionId) {
    const cleanId = String(sessionId ?? "").slice(0, 64);
    if (!/^[a-zA-Z0-9_-]{8,64}$/.test(cleanId)) return null;
    const rows = await this.#rows(
      "SELECT * FROM stepfun_sessions WHERE session_id = ? LIMIT 1",
      [cleanId],
    );
    if (!rows[0]) return null;
    return {
      sessionId: asText(rows[0].session_id),
      activeKbId: rows[0].active_kb_id ? asText(rows[0].active_kb_id) : null,
      lastQuery: asText(rows[0].last_query),
      inferenceBackend: asText(rows[0].inference_backend),
      updatedAt: asNumber(rows[0].updated_at),
    };
  }

  async stats(kbId) {
    const kb = await this.requireKb(kbId);
    const collection = await this.getCollection(kbId);
    const indexedChunks = await collection.count();
    const docRows = await this.client.execute(
      "SELECT COUNT(*) AS docs FROM stepfun_docs WHERE kb_id = ?",
      [kbId],
    );
    return {
      kb,
      indexedChunks,
      documents: asNumber(docRows?.[0]?.docs),
      collection: kb.collectionName,
      dimension: EMBEDDING_DIMENSION,
      fulltextAnalyzer: "ik (smart)",
      vectorIndex: "HNSW / cosine",
      seekdbVersion: this.version,
    };
  }
}

export function sanitiseFulltextQuery(input) {
  return String(input ?? "")
    .normalize("NFKC")
    .replace(/[^\p{L}\p{N}\s]/gu, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 120);
}

export function makeStoreFromEnv(env = process.env) {
  return new KnowledgeStore({
    dataDir: env.STEPFUN_DATA_DIR || path.resolve(process.cwd(), "data"),
    dbName: env.STEPFUN_DB_NAME || DEFAULT_DB_NAME,
  });
}