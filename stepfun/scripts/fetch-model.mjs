#!/usr/bin/env node
/**
 * Downloads the exact ONNX artifacts used by the app if they are missing from
 * public/models. The repository already contains both files; this script is for
 * reproducibility and for users who clone without binary assets.
 */
import fs from "node:fs";
import https from "node:https";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const MODEL_DIR = path.join(
  ROOT,
  "public",
  "models",
  "Xenova",
  "bge-small-zh-v1.5",
);
const BASE = "https://modelscope.cn/models/Xenova/bge-small-zh-v1.5/resolve/master/";
const FILES = [
  ["config.json", "config.json", 716],
  ["tokenizer.json", "tokenizer.json", 439125],
  ["tokenizer_config.json", "tokenizer_config.json", 367],
  ["vocab.txt", "vocab.txt", 109540],
  ["quantize_config.json", "quantize_config.json", 674],
  ["onnx/model_int8.onnx", "onnx/model_int8.onnx", 23903394],
  ["onnx/model_fp16.onnx", "onnx/model_fp16.onnx", 47497427],
];

function download(url, destination, depth = 0) {
  return new Promise((resolve, reject) => {
    const request = https.get(
      url,
      { headers: { "User-Agent": "stepfun-powercontext-kb/1.0" } },
      (response) => {
        if (
          response.statusCode >= 300 &&
          response.statusCode < 400 &&
          response.headers.location &&
          depth < 8
        ) {
          response.resume();
          resolve(download(new URL(response.headers.location, url).toString(), destination, depth + 1));
          return;
        }
        if (response.statusCode !== 200) {
          response.resume();
          reject(new Error(`HTTP ${response.statusCode} for ${url}`));
          return;
        }
        fs.mkdirSync(path.dirname(destination), { recursive: true });
        const stream = fs.createWriteStream(destination);
        response.pipe(stream);
        stream.on("finish", () => stream.close(() => resolve(fs.statSync(destination).size)));
        stream.on("error", reject);
        response.on("error", reject);
      },
    );
    request.on("error", reject);
  });
}

async function main() {
  let downloaded = 0;
  for (const [remote, local, expected] of FILES) {
    const destination = path.join(MODEL_DIR, local);
    if (fs.existsSync(destination) && fs.statSync(destination).size === expected) {
      console.log(`✓ ${local} (${expected.toLocaleString()} bytes)`);
      continue;
    }
    console.log(`↓ ${remote}`);
    const size = await download(BASE + remote, destination);
    if (size !== expected) {
      throw new Error(`${local}: expected ${expected} bytes, got ${size}`);
    }
    downloaded += size;
  }
  const total = FILES.reduce((sum, [, , size]) => sum + size, 0);
  console.log(`\nModel assets ready: ${(total / 1024 / 1024).toFixed(2)} MiB` +
    (downloaded ? ` (${(downloaded / 1024 / 1024).toFixed(2)} MiB downloaded)` : " (all cached)"));
}

main().catch((error) => {
  console.error("Model download failed:", error.message);
  process.exit(1);
});