/**
 * Regenerate the screenshots used by the project site.
 *
 * Prerequisites:
 *   npm install playwright-core
 *   Google Chrome installed (or set CHROME_PATH)
 *   the app is running at APP_URL with demo data loaded (python scripts/demo.py)
 *
 * Usage:
 *   OUT_DIR=../site/assets node scripts/screenshot.mjs
 */
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.env.APP_URL || "http://127.0.0.1:8080";
const CHROME = process.env.CHROME_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe";
const OUT = process.env.OUT_DIR || path.resolve(__dirname, "../site/assets");

async function shot(page, selector, file) {
  if (selector) await page.waitForSelector(selector, { timeout: 20000 });
  await page.waitForTimeout(650);
  await page.screenshot({ path: path.join(OUT, file) });
  console.log("saved", file);
}

const browser = await chromium.launch({ executablePath: CHROME, headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 980 }, deviceScaleFactor: 1.5 });

// Warm up the embedded seekdb + PowerContext so the visible trace shows
// steady-state latency instead of the first-query cold start.
await page.request.post(BASE + "/api/ask", {
  data: { question: "混合检索和向量检索有什么区别？" },
});
await page.waitForTimeout(700);

await page.goto(BASE + "/", { waitUntil: "domcontentloaded" });
await shot(page, ".hero", "overview.png");

await page.click('.nav-item[data-nav="library"]');
await shot(page, ".table-wrap", "library.png");

await page.click('.nav-item[data-nav="ask"]');
await page.waitForSelector("#question");
await page.fill("#question", "注意力机制里为什么要除以 sqrt(d_k)？");
await page.click("#ask-btn");
await page.waitForSelector(".answer-card", { timeout: 30000 });
await page.waitForTimeout(900);
await shot(page, ".answer-card", "ask.png");
await page.locator("#trace-panel").screenshot({ path: path.join(OUT, "trace.png") });
console.log("saved trace.png");

await page.click('.nav-item[data-nav="memory"]');
await shot(page, ".memory-group, .empty", "memory.png");

await page.click('.nav-item[data-nav="digest"]');
await page.click("#digest-btn");
await page.waitForSelector(".digest-preview", { timeout: 20000 });
await shot(page, ".digest-preview", "digest.png");

await browser.close();