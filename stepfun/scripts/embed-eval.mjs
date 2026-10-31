#!/usr/bin/env node
/**
 * Phase 1 of the quality benchmark: compute document/query embeddings for the
 * FP32, FP16 and INT8 ONNX variants. Runs in a process without seekdb so that
 * ONNX Runtime threads and seekdb's native engine never share a process.
 */
import fs from "node:fs";
import https from "node:https";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { pipeline, env } from "@huggingface/transformers";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const MODEL_DIR = path.join(ROOT, "public", "models", "Xenova", "bge-small-zh-v1.5");
const CACHE = path.join(ROOT, ".bench-cache");
const CACHE_FILE = path.join(CACHE, "eval-embeddings.json");
const QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章：";
const dataset = JSON.parse(fs.readFileSync(path.join(ROOT, "benchmarks", "dataset.json"), "utf8"));

const variants = [
  { name: "fp32", label: "FP32 baseline", dtype: "fp32", file: "model.onnx", bytes: 94851877 },
  { name: "fp16", label: "FP16", dtype: "fp16", file: "model_fp16.onnx", bytes: 47497427 },
  { name: "int8", label: "INT8", dtype: "int8", file: "model_int8.onnx", bytes: 23903394 },
];

function download(url, destination, redirects = 0) {
  return new Promise((resolve, reject) => {
    https
      .get(url, { headers: { "User-Agent": "Mozilla/5.0 stepknow-eval" } }, (response) => {
        if (
          response.statusCode >= 300 &&
          response.statusCode < 400 &&
          response.headers.location &&
          redirects < 8
        ) {
          response.resume();
          resolve(download(new URL(response.headers.location, url).toString(), destination, redirects + 1));
          return;
        }
        if (response.statusCode !== 200) {
          response.resume();
          reject(new Error(`HTTP ${response.statusCode}`));
          return;
        }
        fs.mkdirSync(path.dirname(destination), { recursive: true });
        const stream = fs.createWriteStream(destination);
        response.pipe(stream);
        stream.on("finish", () => stream.close(() => resolve(fs.statSync(destination).size)));
        stream.on("error", reject);
      })
      .on("error", reject);
  });
}

async function ensureFp32() {
  const destination = path.join(CACHE, "model.onnx");
  if (fs.existsSync(destination) && fs.statSync(destination).size === 94851877) return destination;
  console.log("↓ downloading FP32 baseline from ModelScope (90.46 MiB)…");
  await download(
    "https://modelscope.cn/models/Xenova/bge-small-zh-v1.5/resolve/master/onnx/model.onnx",
    destination,
  );
  return destination;
}

function prepareModelDir(variant, fp32Path) {
  const dir = path.join(CACHE, `model-${variant.name}`);
  fs.mkdirSync(path.join(dir, "onnx"), { recursive: true });
  for (const file of ["config.json", "tokenizer.json", "tokenizer_config.json", "vocab.txt"]) {
    fs.copyFileSync(path.join(MODEL_DIR, file), path.join(dir, file));
  }
  const source = variant.name === "fp32" ? fp32Path : path.join(MODEL_DIR, "onnx", variant.file);
  const target = path.join(dir, "onnx", variant.file);
  if (!fs.existsSync(target) || fs.statSync(target).size !== fs.statSync(source).size) {
    fs.copyFileSync(source, target);
  }
  return dir;
}

async function main() {
  fs.mkdirSync(CACHE, { recursive: true });
  env.allowRemoteModels = false;
  env.allowLocalModels = true;
  const fp32Path = await ensureFp32();
  const output = {
    generatedAt: new Date().toISOString(),
    model: "Xenova/bge-small-zh-v1.5",
    runtime: `@huggingface/transformers ${JSON.parse(fs.readFileSync(path.join(ROOT, "node_modules/@huggingface/transformers/package.json"), "utf8")).version}`,
    dataset: dataset.name,
    variants: {},
  };
  for (const variant of variants) {
    const modelDir = prepareModelDir(variant, fp32Path);
    console.log(`\n=== embedding ${variant.label} ===`);
    const loadStart = performance.now();
    const extractor = await pipeline("feature-extraction", modelDir, {
      device: "cpu",
      dtype: variant.dtype,
    });
    const loadMs = Math.round(performance.now() - loadStart);
    const docStart = performance.now();
    const docOutput = await extractor(
      dataset.docs.map((doc) => `${doc.title}\n${doc.content}`),
      { pooling: "cls", normalize: true },
    );
    const docEmbeddingMs = Math.round(performance.now() - docStart);
    const queryStart = performance.now();
    const queryOutput = await extractor(
      dataset.queries.map((query) => `${QUERY_PREFIX}${query.query}`),
      { pooling: "cls", normalize: true },
    );
    const queryEmbeddingMs = Math.round(performance.now() - queryStart);
    output.variants[variant.name] = {
      ...variant,
      loadMs,
      docEmbeddingMs,
      docEmbeddingDocsPerSecond: Number((dataset.docs.length / (docEmbeddingMs / 1000)).toFixed(3)),
      queryEmbeddingMs,
      docVectors: docOutput.tolist(),
      queryVectors: queryOutput.tolist(),
    };
    console.log(
      `${variant.label}: docs ${docEmbeddingMs} ms, queries ${queryEmbeddingMs} ms, load ${loadMs} ms`,
    );
    await extractor.dispose?.();
  }
  fs.writeFileSync(CACHE_FILE, JSON.stringify(output));
  console.log(`\nWrote ${CACHE_FILE}`);
  process.kill(process.pid, "SIGKILL");
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});