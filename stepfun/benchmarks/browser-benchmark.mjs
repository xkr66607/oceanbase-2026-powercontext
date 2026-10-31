/**
 * Browser-side latency benchmark.
 *
 * Prerequisites:
 *   npm run build && npm start
 *   (the app must contain at least one knowledge base with documents)
 *
 * Run:
 *   CHROME_PATH="/path/to/chrome" APP_URL="http://127.0.0.1:8787" npm run bench:browser
 *
 * It measures 10 warm queries in WebGPU and then 10 in WASM, parses the app's
 * own telemetry (query embedding / seekdb / end-to-end) and writes JSON next to
 * this file. No vectors or results are replayed: every query goes through the
 * live browser model and the live seekdb instance.
 */
import { chromium } from "playwright-core";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const OUT = path.join(HERE, "browser-latest.json");
const URL = process.env.APP_URL || "http://127.0.0.1:8787";
const CANDIDATES = [
  process.env.CHROME_PATH,
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "/usr/bin/google-chrome",
  "/usr/bin/chromium",
  "/usr/bin/chromium-browser",
].filter(Boolean);
const CHROME = CANDIDATES.find((candidate) => fs.existsSync(candidate));
if (!CHROME) {
  console.error("No Chrome/Chromium found. Set CHROME_PATH.");
  process.exit(1);
}

const queries = [
  "seekdb 的混合检索是怎么融合的？",
  "浏览器里怎么做本地向量化？",
  "INT8 量化后模型小多少？",
  "WebGPU 不可用时会怎样？",
  "HNSW 索引如何保证新文档可检索？",
  "RRF 的公式是什么？",
  "我的文档会不会上传到云端？",
  "IK 分词器有什么作用？",
  "OceanBase 和 seekdb 有什么区别？",
  "如何评估检索质量？",
];

function parseTelemetry(text) {
  const number = (re) => {
    const match = text.match(re);
    return match ? Number(match[1]) : null;
  };
  return {
    e2e: number(/端到端\s+([\d.]+)\s+ms/),
    embedding: number(/查询向量化\s+([\d.]+)\s+ms/),
    seekdb: number(/seekdb 检索\s+([\d.]+)\s+ms/),
    server: number(/服务端\s+([\d.]+)\s+ms/),
  };
}

function summarize(values) {
  const sorted = values.filter((value) => value != null).sort((a, b) => a - b);
  if (!sorted.length) return null;
  const mid = Math.floor(sorted.length / 2);
  return {
    n: sorted.length,
    min: sorted[0],
    median: sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2,
    p95: sorted[Math.max(0, Math.ceil(sorted.length * 0.95) - 1)],
    max: sorted[sorted.length - 1],
    values: sorted,
  };
}

const browser = await chromium.launch({
  executablePath: CHROME,
  headless: process.env.HEADLESS === "1",
  args: ["--enable-unsafe-webgpu", "--enable-features=Vulkan,WebGPU", "--no-sandbox"],
});
const context = await browser.newContext({ viewport: { width: 1440, height: 1100 } });
const page = await context.newPage();
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
page.on("console", (message) => {
  if (message.type() === "error" && !message.text().includes("onnxruntime")) errors.push(message.text());
});

async function waitForBadge(part) {
  await page.waitForFunction(
    (value) => document.querySelector(".engine-badge")?.textContent?.includes(value),
    part,
    { timeout: 180000 },
  );
  await page.waitForTimeout(400);
}

async function runTen(label) {
  const results = [];
  for (const query of queries) {
    const responsePromise = page.waitForResponse(
      (response) => response.url().includes("/search") && response.request().method() === "POST",
      { timeout: 120000 },
    );
    const input = page.getByLabel("检索问题");
    await input.fill(query);
    await input.press("Enter");
    const response = await responsePromise;
    if (!response.ok()) throw new Error(`search HTTP ${response.status()}`);
    await page.waitForTimeout(250);
    const metrics = parseTelemetry(await page.locator(".search-telemetry").innerText());
    const count = await page.locator(".result-card").count();
    results.push({ query, count, ...metrics });
    console.log(label, query, JSON.stringify(metrics), "hits", count);
  }
  return {
    raw: results,
    e2e: summarize(results.map((r) => r.e2e)),
    embedding: summarize(results.map((r) => r.embedding)),
    seekdb: summarize(results.map((r) => r.seekdb)),
    server: summarize(results.map((r) => r.server)),
  };
}

try {
  await page.goto(URL, { waitUntil: "networkidle", timeout: 60000 });
  await page.waitForTimeout(1500);
  const initial = await page.locator(".engine-badge").innerText();
  if (!initial.includes("WebGPU")) {
    await page.locator(".backend-select select").selectOption("webgpu");
  }
  await waitForBadge("WebGPU");
  const webgpu = await runTen("WEBGPU");

  await page.locator(".backend-select select").selectOption("wasm");
  await waitForBadge("WASM");
  const wasm = await runTen("WASM");

  const output = {
    measuredAt: new Date().toISOString(),
    browser: await page.evaluate(() => navigator.userAgent),
    url: URL,
    corpus: { documents: 12, chunks: 13 },
    queries,
    webgpu,
    wasm,
    errors,
  };
  fs.writeFileSync(OUT, JSON.stringify(output, null, 2));
  console.log(`Wrote ${OUT}`);
  console.log(JSON.stringify({ webgpu, wasm }, null, 2));
} finally {
  await browser.close();
}