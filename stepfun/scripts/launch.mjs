#!/usr/bin/env node
/**
 * Cross-platform launcher for the StepKnow API.
 *
 * On Linux, seekdb's native addon is loaded with dlopen(). The bundled
 * libseekdb.so uses thread-local storage, so on newer glibc/Node versions it
 * must be present at process start (LD_PRELOAD) rather than loaded lazily.
 * This launcher finds/downloads the seekdb-js bindings, creates a libaio
 * compatibility symlink when the distro only ships libaio1t64, and then
 * re-executes the real server with the right loader environment.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..");
const SERVER = path.join(ROOT, "server", "index.mjs");

function walkForFile(dir, target, depth = 0) {
  if (!fs.existsSync(dir) || depth > 5) return null;
  let entries;
  try {
    entries = fs.readdirSync(dir, { withFileTypes: true });
  } catch {
    return null;
  }
  for (const entry of entries) {
    const full = path.join(dir, entry.name);
    if (entry.isFile() && entry.name === target) return full;
  }
  for (const entry of entries) {
    if (!entry.isDirectory()) continue;
    const found = walkForFile(path.join(dir, entry.name), target, depth + 1);
    if (found) return found;
  }
  return null;
}

function findLibaio() {
  const candidates = [
    "/usr/lib/x86_64-linux-gnu/libaio.so.1",
    "/lib/x86_64-linux-gnu/libaio.so.1",
    "/usr/lib/aarch64-linux-gnu/libaio.so.1",
    "/lib/aarch64-linux-gnu/libaio.so.1",
  ];
  for (const candidate of candidates) {
    if (fs.existsSync(candidate)) return null;
  }
  const dirs = ["/usr/lib/x86_64-linux-gnu", "/lib/x86_64-linux-gnu", "/usr/lib/aarch64-linux-gnu"];
  let source = null;
  for (const dir of dirs) {
    if (!fs.existsSync(dir)) continue;
    const match = fs.readdirSync(dir).find((name) => /^libaio\.so\.1t64(\.|$)/.test(name));
    if (match) {
      source = path.join(dir, match);
      break;
    }
  }
  if (!source) return null;
  const localDir = path.join(os.homedir(), ".cache", "stepfun", "lib");
  fs.mkdirSync(localDir, { recursive: true });
  const target = path.join(localDir, "libaio.so.1");
  try {
    if (!fs.existsSync(target)) fs.symlinkSync(source, target);
  } catch (error) {
    console.warn(`[stepfun] could not create libaio symlink: ${error.message}`);
    return null;
  }
  return localDir;
}

async function prepareLinuxLoaderEnv() {
  const env = { ...process.env };
  const cacheRoot =
    env.SEEKDB_BINDINGS_CACHE_DIR || path.join(os.homedir(), ".seekdb", "bindings");
  let libseekdb = walkForFile(cacheRoot, "libseekdb.so");
  if (!libseekdb) {
    console.log("[stepfun] seekdb native bindings not cached; downloading…");
    try {
      const bindings = await import("@seekdb/js-bindings");
      if (typeof bindings.getNativeBindingAsync === "function") {
        await bindings.getNativeBindingAsync();
      }
    } catch (error) {
      const message = String(error?.message ?? error);
      if (!/libaio|static TLS|ERR_DLOPEN/i.test(message)) {
        console.warn(`[stepfun] binding preload skipped: ${message}`);
      }
    }
    libseekdb = walkForFile(cacheRoot, "libseekdb.so");
  }
  if (!libseekdb) {
    console.warn(
      "[stepfun] libseekdb.so was not found. The server will start and report the native addon error; " +
        "set SEEKDB_BINDINGS_CACHE_DIR or run `npm run setup` with network access.",
    );
    return env;
  }
  const bindingDir = path.dirname(libseekdb);
  const libaioDir = findLibaio();
  env.LD_LIBRARY_PATH = [bindingDir, libaioDir, env.LD_LIBRARY_PATH]
    .filter(Boolean)
    .join(":");
  if (!String(env.LD_PRELOAD ?? "").includes("libseekdb.so")) {
    env.LD_PRELOAD = [libseekdb, env.LD_PRELOAD].filter(Boolean).join(":");
  }
  env.STEPFUN_SEEKDB_PRELOADED = "1";
  return env;
}

async function main() {
  let env = { ...process.env };
  if (process.platform === "linux") {
    env = await prepareLinuxLoaderEnv();
  }
  const child = spawn(process.execPath, [SERVER], {
    cwd: ROOT,
    env,
    stdio: "inherit",
  });
  child.on("error", (error) => {
    console.error("[stepfun] failed to start server:", error);
    process.exit(1);
  });
  child.on("exit", (code, signal) => {
    if (signal) process.kill(process.pid, signal);
    else process.exit(code ?? 0);
  });
  for (const signal of ["SIGINT", "SIGTERM"]) {
    process.on(signal, () => child.kill(signal));
  }
}

main().catch((error) => {
  console.error("[stepfun] launcher failed:", error);
  process.exit(1);
});