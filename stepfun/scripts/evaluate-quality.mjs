#!/usr/bin/env node
/**
 * Retrieval quality evaluation for FP32 / FP16 / INT8.
 *
 * Because quantization only changes the dense embedding branch, quality is
 * measured with exact cosine ranking on the same 512-d vectors that the app
 * writes to seekdb. This removes ANN approximation from the comparison and
 * isolates the effect of weight precision. The production app uses those
 * vectors through seekdb's HNSW index and DBMS_HYBRID_SEARCH RRF; an
 * end-to-end seekdb run is documented separately in TECHNICAL_NOTE.md.
 *
 * Embeddings are produced by scripts/embed-eval.mjs in a separate process.
 */
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const CACHE = path.join(ROOT, ".bench-cache");
const CACHE_FILE = path.join(CACHE, "eval-embeddings.json");
const REPORT = path.join(ROOT, "benchmarks", "quality-results.json");
const DATASET = path.join(ROOT, "benchmarks", "dataset.json");
const TOP_K = 10;
const dataset = JSON.parse(fs.readFileSync(DATASET, "utf8"));

function ensureEmbeddings() {
  if (fs.existsSync(CACHE_FILE)) {
    try {
      const cached = JSON.parse(fs.readFileSync(CACHE_FILE, "utf8"));
      if (
        cached.dataset === dataset.name &&
        cached.variants?.fp32 &&
        cached.variants?.fp16 &&
        cached.variants?.int8
      ) {
        return cached;
      }
    } catch {
      // regenerate below
    }
  }
  console.log("Embedding cache missing/invalid; running scripts/embed-eval.mjs…");
  const result = spawnSync(process.execPath, [path.join(ROOT, "scripts", "embed-eval.mjs")], {
    cwd: ROOT,
    stdio: "inherit",
    env: process.env,
  });
  if (result.status !== 0) throw new Error("embed-eval.mjs failed");
  return JSON.parse(fs.readFileSync(CACHE_FILE, "utf8"));
}

function recallAt(ids, qrels, k) {
  const relevant = new Set(Object.keys(qrels));
  const hits = ids.slice(0, k).filter((id) => relevant.has(id)).length;
  return relevant.size ? hits / relevant.size : 0;
}

function ndcgAt(ids, qrels, k) {
  let dcg = 0;
  ids.slice(0, k).forEach((id, index) => {
    const grade = qrels[id] ?? 0;
    if (grade > 0) dcg += (2 ** grade - 1) / Math.log2(index + 2);
  });
  const ideal = Object.values(qrels)
    .sort((a, b) => b - a)
    .slice(0, k)
    .reduce((sum, grade, index) => sum + (2 ** grade - 1) / Math.log2(index + 2), 0);
  return ideal ? dcg / ideal : 0;
}

function mrrAt(ids, qrels) {
  for (let index = 0; index < ids.length; index += 1) {
    if ((qrels[ids[index]] ?? 0) > 0) return 1 / (index + 1);
  }
  return 0;
}

const mean = (values) =>
  values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : 0;
const round = (value, digits = 4) => Number(value.toFixed(digits));

function dot(a, b) {
  let sum = 0;
  for (let i = 0; i < a.length; i += 1) sum += a[i] * b[i];
  return sum;
}

function main() {
  const embeddings = ensureEmbeddings();
  const results = [];
  for (const name of ["fp32", "fp16", "int8"]) {
    const data = embeddings.variants[name];
    const recall5 = [];
    const ndcg10 = [];
    const mrr10 = [];
    const perQuery = [];
    for (let queryIndex = 0; queryIndex < dataset.queries.length; queryIndex += 1) {
      const query = dataset.queries[queryIndex];
      const queryVector = data.queryVectors[queryIndex];
      const ranked = dataset.docs
        .map((doc, docIndex) => ({
          id: doc.id,
          score: dot(queryVector, data.docVectors[docIndex]),
        }))
        .sort((a, b) => b.score - a.score)
        .slice(0, TOP_K)
        .map((entry) => entry.id);
      recall5.push(recallAt(ranked, query.qrels, 5));
      ndcg10.push(ndcgAt(ranked, query.qrels, 10));
      mrr10.push(mrrAt(ranked, query.qrels));
      perQuery.push({
        queryId: query.id,
        query: query.query,
        top5: ranked.slice(0, 5),
        relevant: Object.keys(query.qrels),
        recall5: round(recall5.at(-1)),
        ndcg10: round(ndcg10.at(-1)),
      });
    }
    results.push({
      variant: name,
      label: data.label,
      dtype: data.dtype,
      modelFile: data.file,
      modelBytes: data.bytes,
      modelMiB: round(data.bytes / 1024 / 1024, 2),
      compressionRatioToFp32: round(embeddings.variants.fp32.bytes / data.bytes, 4),
      fp32SizeMiB: round(embeddings.variants.fp32.bytes / 1024 / 1024, 2),
      embeddingRuntime: {
        loadMs: data.loadMs,
        docEmbeddingMs: data.docEmbeddingMs,
        docEmbeddingDocsPerSecond: data.docEmbeddingDocsPerSecond,
        queryEmbeddingMs: data.queryEmbeddingMs,
        queryEmbeddingMsPerQuery: round(data.queryEmbeddingMs / dataset.queries.length, 2),
      },
      ranking: {
        recall5: round(mean(recall5)),
        ndcg10: round(mean(ndcg10)),
        mrr10: round(mean(mrr10)),
      },
      perQuery,
    });
  }

  const baseline = results[0];
  for (const result of results) {
    result.deltaVsFp32 = {
      recall5: round(result.ranking.recall5 - baseline.ranking.recall5),
      ndcg10: round(result.ranking.ndcg10 - baseline.ranking.ndcg10),
      mrr10: round(result.ranking.mrr10 - baseline.ranking.mrr10),
    };
  }

  const report = {
    generatedAt: new Date().toISOString(),
    dataset: dataset.name,
    datasetSize: { documents: dataset.docs.length, queries: dataset.queries.length },
    runtime: embeddings.runtime,
    method:
      "Exact cosine ranking over 512-d normalized embeddings. The production app stores the same vectors in seekdb and uses " +
      "DBMS_HYBRID_SEARCH (IK fulltext + HNSW cosine, RRF). Exact ranking isolates quantization effects from ANN approximation.",
    metrics: ["Recall@5", "nDCG@10", "MRR@10"],
    caveat:
      "Embedding numbers are CPU-only quality runs, separate from browser WebGPU/WASM latency. " +
      "The INT8 artifact is the upstream Xenova model_int8.onnx; quantize_config.json records per-channel QInt8, reduce_range=true.",
    variants: results,
  };
  fs.writeFileSync(REPORT, JSON.stringify(report, null, 2));
  console.log(`\nWrote ${REPORT}`);
  console.log(
    results
      .map(
        (result) =>
          `${result.label.padEnd(14)} R@5=${result.ranking.recall5.toFixed(3)} ` +
          `nDCG@10=${result.ranking.ndcg10.toFixed(3)} MRR=${result.ranking.mrr10.toFixed(3)} ` +
          `size=${result.modelMiB} MiB`,
      )
      .join("\n"),
  );
}

try {
  main();
} catch (error) {
  console.error(error);
  process.exit(1);
}