import { pickDocumentTitle } from "./chunker";

export interface ParsedFile {
  title: string;
  sourceName: string;
  mime: string;
  sizeBytes: number;
  content: string;
}

export const MAX_FILE_BYTES = 2 * 1024 * 1024;
export const MAX_CONTENT_CHARS = 600_000;

const TEXT_EXTENSIONS = new Set([
  "txt",
  "md",
  "markdown",
  "csv",
  "tsv",
  "json",
  "jsonl",
  "html",
  "htm",
  "log",
  "yaml",
  "yml",
  "xml",
  "ini",
  "conf",
  "sql",
  "ts",
  "js",
  "py",
]);

export function isSupportedFile(file: File) {
  const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
  return TEXT_EXTENSIONS.has(ext) || file.type.startsWith("text/");
}

export async function parseTextFile(file: File): Promise<ParsedFile> {
  if (!isSupportedFile(file)) {
    throw new Error(`${file.name} 不是受支持的文本格式（支持 txt / md / csv / json / html 等）`);
  }
  if (file.size > MAX_FILE_BYTES) {
    throw new Error(`${file.name} 超过 ${(MAX_FILE_BYTES / 1024 / 1024).toFixed(0)} MB 限制`);
  }
  const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
  let content = await file.text();
  let title = pickDocumentTitle(file.name, content);

  if (ext === "html" || ext === "htm") {
    const doc = new DOMParser().parseFromString(content, "text/html");
    doc.querySelectorAll("script,style,noscript,svg").forEach((node) => node.remove());
    const htmlTitle = doc.querySelector("title")?.textContent?.trim();
    if (htmlTitle) title = htmlTitle.slice(0, 120);
    content = (doc.body?.innerText ?? doc.body?.textContent ?? "").replace(/\n{3,}/g, "\n\n").trim();
  } else if (ext === "json") {
    try {
      content = JSON.stringify(JSON.parse(content), null, 2);
    } catch {
      // Keep the original text when the JSON is malformed; useful for logs.
    }
  } else if (ext === "csv" || ext === "tsv") {
    content = content.replace(/^\uFEFF/, "");
  }

  if (!content.trim()) throw new Error(`${file.name} 没有可索引的文本`);
  if (content.length > MAX_CONTENT_CHARS) {
    throw new Error(
      `${file.name} 有 ${content.length.toLocaleString()} 字符，超过 ${MAX_CONTENT_CHARS.toLocaleString()} 字符上限`,
    );
  }
  return {
    title,
    sourceName: file.name,
    mime: file.type || guessMime(ext),
    sizeBytes: file.size,
    content,
  };
}

export function parsedTextDocument(input: {
  title: string;
  content: string;
  sourceName?: string;
  mime?: string;
}): ParsedFile {
  const content = input.content.trim();
  if (!content) throw new Error("文本不能为空");
  if (content.length > MAX_CONTENT_CHARS) {
    throw new Error(`文本超过 ${MAX_CONTENT_CHARS.toLocaleString()} 字符上限`);
  }
  return {
    title: (input.title.trim() || pickDocumentTitle("粘贴文本", content)).slice(0, 120),
    sourceName: input.sourceName ?? "粘贴文本",
    mime: input.mime ?? "text/plain",
    sizeBytes: new Blob([content]).size,
    content,
  };
}

function guessMime(ext: string) {
  switch (ext) {
    case "md":
    case "markdown":
      return "text/markdown";
    case "csv":
      return "text/csv";
    case "json":
      return "application/json";
    case "html":
    case "htm":
      return "text/html";
    default:
      return "text/plain";
  }
}

export async function sha256(text: string) {
  const bytes = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest))
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("");
}

export function formatBytes(bytes: number) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}