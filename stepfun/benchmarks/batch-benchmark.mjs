/**
 * In-app batch-size microbenchmark.
 *
 * The app's diagnostics modal exposes a button that runs the same 16 texts with
 * batch sizes 1/8/16 on the currently selected backend. This script clicks it in
 * WebGPU and WASM, then writes the parsed tables to batch-latest.json.
 *
 * Prerequisites: the app is running (`npm start`), Chrome installed.
 */
import { chromium } from "playwright-core";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const OUT = path.join(HERE, "batch-latest.json");
const URL = process.env.APP_URL || "http://127.0.0.1:8787";
const CANDIDATES = [
  process.env.CHROME_PATH,
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "/usr/bin/google-chrome",
  "/usr/bin/chromium",
].filter(Boolean);
const CHROME = CANDIDATES.find((candidate) => fs.existsSync(candidate));
if (!CHROME) {
  console.error("No Chrome/Chromium found. Set CHROME_PATH.");
  process.exit(1);
}

const browser = await chromium.launch({
  executablePath: CHROME,
  headless: process.env.HEADLESS === "1",
  args: ["--enable-unsafe-webgpu", "--enable-features=Vulkan,WebGPU", "--no-sandbox"],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });

async function waitForBadge(text) {
  await page.waitForFunction(
    (value) => document.querySelector(".engine-badge")?.textContent?.includes(value),
    text,
    { timeout: 180000 },
  );
  await page.waitForTimeout(400);
}

async function bench(label) {
  await page.locator(".diagnostics-button").click();
  await page.waitForTimeout(400);
  await page.getByRole("button", { name: /运行 16 段基准/ }).click();
  await page.waitForFunction(
    () => document.body.innerText.includes("批大小") && document.querySelectorAll(".diagnostics-section table").length >= 2,
    null,
    { timeout: 180000 },
  );
  await page.waitForTimeout(400);
  const section = page.locator(".diagnostics-section").filter({ hasText: "批处理基准" });
  const table = await section.locator("table").innerText();
  const note = await section.locator(".fine-print").innerText();
  await page.locator(".modal .icon-button").last().click();
  await page.waitForTimeout(300);
  const rows = table
    .split("\n")
    .slice(1)
    .map((line) => {
      const [batchSize, total, items, chars] = line.split("\t");
      return { batchSize, total, itemsPerSecond: items, charsPerSecond: chars };
    });
  return { backend: label, table, rows, note };
}

try {
  await page.goto(URL, { waitUntil: "networkidle", timeout: 60000 });
  await page.waitForTimeout(1200);
  const initial = await page.locator(".engine-badge").innerText();
  if (!initial.includes("WebGPU")) {
    await page.locator(".backend-select select").selectOption("webgpu");
  }
  await waitForBadge("WebGPU");
  const webgpu = await bench("WebGPU");
  await page.locator(".backend-select select").selectOption("wasm");
  await waitForBadge("WASM");
  const wasm = await bench("WASM");
  const output = { measuredAt: new Date().toISOString(), url: URL, webgpu, wasm };
  fs.writeFileSync(OUT, JSON.stringify(output, null, 2));
  console.log(`Wrote ${OUT}`);
  console.log(JSON.stringify(output, null, 2));
} finally {
  await browser.close();
}