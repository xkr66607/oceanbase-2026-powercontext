#!/usr/bin/env node
/**
 * One-time environment setup:
 *   1. verify the bundled ONNX model;
 *   2. ensure the seekdb-js native binding is cached;
 *   3. on Linux, create a libaio.so.1 compatibility symlink when the distro
 *      only provides libaio1t64.
 *
 * `npm start` also performs the loader checks, so this script is optional.
 */
import AdmZip from "adm-zip";
import fs from "node:fs";
import https from "node:https";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const MODEL_DIR = path.join(ROOT, "public", "models", "Xenova", "bge-small-zh-v1.5");
const EXPECTED_MODEL_FILES = [
  "config.json",
  "tokenizer.json",
  "tokenizer_config.json",
  "vocab.txt",
  "onnx/model_int8.onnx",
  "onnx/model_fp16.onnx",
];

function platformKey() {
  const arch = process.arch === "arm64" ? "arm64" : "x64";
  return `${process.platform}-${arch}`;
}

function cacheRoot() {
  return (
    process.env.SEEKDB_BINDINGS_CACHE_DIR ||
    path.join(os.homedir(), ".seekdb", "bindings")
  );
}

function findDefaultBaseUrl() {
  const entry = require.resolve("@seekdb/js-bindings", { paths: [ROOT] });
  const modulePath = path.join(path.dirname(entry), "download.js");
  const source = fs.readFileSync(modulePath, "utf8");
  const match = source.match(/DEFAULT_BASE_URL\s*=\s*"([^"]+)"/);
  if (!match) throw new Error("Cannot read seekdb binding download URL");
  return match[1];
}

function download(url, destination, redirects = 0) {
  return new Promise((resolve, reject) => {
    const request = https.get(
      url,
      { headers: { "User-Agent": "stepfun-powercontext-kb/1.0" } },
      (response) => {
        if (
          response.statusCode >= 300 &&
          response.statusCode < 400 &&
          response.headers.location &&
          redirects < 8
        ) {
          response.resume();
          resolve(
            download(
              new URL(response.headers.location, url).toString(),
              destination,
              redirects + 1,
            ),
          );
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

async function ensureBindings() {
  if (process.env.SEEKDB_BINDINGS_ARCHIVE) {
    return extractArchive(process.env.SEEKDB_BINDINGS_ARCHIVE);
  }
  try {
    const bindings = await import("@seekdb/js-bindings");
    if (typeof bindings.getNativeBindingAsync === "function") {
      await bindings.getNativeBindingAsync();
      console.log("✓ seekdb native binding loaded from cache");
      return;
    }
  } catch (error) {
    console.log(`[setup] SDK binding load skipped: ${String(error?.message ?? error)}`);
  }
  const baseUrl = findDefaultBaseUrl();
  const version = new URL(baseUrl).pathname.split("/").filter(Boolean).pop();
  const platform = platformKey();
  const zipDir = path.join(cacheRoot(), version, platform);
  const zipPath = path.join(zipDir, `seekdb-js-bindings-${platform}.zip`);
  if (!fs.existsSync(path.join(zipDir, "seekdb.node"))) {
    if (!fs.existsSync(zipPath)) {
      const url = `${baseUrl.replace(/\/$/, "")}/seekdb-js-bindings-${platform}.zip`;
      console.log(`↓ ${url}`);
      let lastError;
      for (let attempt = 1; attempt <= 3; attempt += 1) {
        try {
          await download(url, zipPath);
          lastError = null;
          break;
        } catch (error) {
          lastError = error;
          await new Promise((resolve) => setTimeout(resolve, 1000 * attempt));
        }
      }
      if (lastError) throw lastError;
    }
    new AdmZip(zipPath).extractAllTo(zipDir, true);
  }
  if (!fs.existsSync(path.join(zipDir, "seekdb.node"))) {
    throw new Error(`seekdb native binding missing in ${zipDir}`);
  }
  console.log(`✓ seekdb native binding ready: ${zipDir}`);
}

function extractArchive(archive) {
  if (!fs.existsSync(archive)) throw new Error(`Archive not found: ${archive}`);
  const baseUrl = findDefaultBaseUrl();
  const version = new URL(baseUrl).pathname.split("/").filter(Boolean).pop();
  const zipDir = path.join(cacheRoot(), version, platformKey());
  new AdmZip(archive).extractAllTo(zipDir, true);
  console.log(`✓ extracted ${archive} -> ${zipDir}`);
}

function ensureLibaio() {
  if (process.platform !== "linux") return;
  const candidates = [
    "/usr/lib/x86_64-linux-gnu/libaio.so.1",
    "/lib/x86_64-linux-gnu/libaio.so.1",
    "/usr/lib/aarch64-linux-gnu/libaio.so.1",
  ];
  if (candidates.some((candidate) => fs.existsSync(candidate))) {
    console.log("✓ libaio.so.1 already present");
    return;
  }
  const dirs = ["/usr/lib/x86_64-linux-gnu", "/lib/x86_64-linux-gnu"];
  let source = null;
  for (const dir of dirs) {
    if (!fs.existsSync(dir)) continue;
    const match = fs.readdirSync(dir).find((name) => /^libaio\.so\.1t64(\.|$)/.test(name));
    if (match) {
      source = path.join(dir, match);
      break;
    }
  }
  if (!source) {
    console.warn(
      "! libaio not found. Install it with: sudo apt-get install libaio1t64 (or libaio1)",
    );
    return;
  }
  const localDir = path.join(os.homedir(), ".cache", "stepfun", "lib");
  fs.mkdirSync(localDir, { recursive: true });
  const target = path.join(localDir, "libaio.so.1");
  if (!fs.existsSync(target)) fs.symlinkSync(source, target);
  console.log(`✓ libaio compatibility symlink: ${target} -> ${source}`);
}

async function main() {
  let missing = 0;
  for (const relative of EXPECTED_MODEL_FILES) {
    const full = path.join(MODEL_DIR, relative);
    if (fs.existsSync(full)) continue;
    if (relative.includes("model_fp16.onnx")) {
      const parts = [1, 2, 3].every((index) =>
        fs.existsSync(path.join(MODEL_DIR, "onnx", `model_fp16.onnx.part${index}`)),
      );
      if (parts) continue;
    }
    console.warn(`! missing model asset: ${relative}`);
    missing += 1;
  }
  if (missing) {
    console.log("Run `node scripts/fetch-model.mjs` to download missing ONNX files.");
  } else {
    console.log("✓ bundled ONNX model assets present");
  }
  ensureLibaio();
  await ensureBindings();
  console.log("\nSetup complete. Run `npm start` (after `npm run build`) or `npm run dev`.");
}

main().catch((error) => {
  console.error("Setup failed:", error);
  process.exit(1);
});