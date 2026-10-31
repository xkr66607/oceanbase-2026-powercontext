#!/usr/bin/env node
/**
 * GitHub's REST blob API rejects very large request bodies, so the 45.30 MiB
 * FP16 ONNX file is stored in three parts. The actual ONNX file is reconstructed
 * before every `npm run build`/`npm start`/`npm run dev`.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const DIR = path.join(ROOT, "public", "models", "Xenova", "bge-small-zh-v1.5", "onnx");
const TARGET = path.join(DIR, "model_fp16.onnx");
const PARTS = [1, 2, 3].map((index) => path.join(DIR, `model_fp16.onnx.part${index}`));
const EXPECTED_SIZE = 47_497_427;
const EXPECTED_SHA256 = "60d0fe5eb8d4e251d4b24dff010a2625c10a013503f0d09f625e8a9b0311315f";

function sha256(file) {
  const digest = crypto.createHash("sha256");
  const stream = fs.createReadStream(file);
  return new Promise((resolve, reject) => {
    stream.on("data", (chunk) => digest.update(chunk));
    stream.on("end", () => resolve(digest.digest("hex")));
    stream.on("error", reject);
  });
}

async function main() {
  if (fs.existsSync(TARGET) && fs.statSync(TARGET).size === EXPECTED_SIZE) {
    const hash = await sha256(TARGET);
    if (hash === EXPECTED_SHA256) {
      console.log("✓ FP16 ONNX model already assembled");
      return;
    }
  }
  if (!PARTS.every((part) => fs.existsSync(part))) {
    console.warn("! FP16 parts are missing; run `node scripts/fetch-model.mjs` to download.");
    return;
  }
  const temporary = `${TARGET}.assembling`;
  const out = fs.createWriteStream(temporary);
  for (const part of PARTS) {
    await new Promise((resolve, reject) => {
      const input = fs.createReadStream(part);
      input.on("error", reject);
      input.on("end", resolve);
      input.pipe(out, { end: false });
    });
  }
  await new Promise((resolve) => out.end(resolve));
  const size = fs.statSync(temporary).size;
  const hash = await sha256(temporary);
  if (size !== EXPECTED_SIZE || hash !== EXPECTED_SHA256) {
    fs.rmSync(temporary, { force: true });
    throw new Error(`FP16 assembly failed: size=${size}, sha256=${hash}`);
  }
  fs.renameSync(temporary, TARGET);
  console.log(`✓ assembled FP16 ONNX (${size.toLocaleString()} bytes, sha256 verified)`);
}

main().catch((error) => {
  console.error("FP16 assembly failed:", error.message);
  process.exit(1);
});