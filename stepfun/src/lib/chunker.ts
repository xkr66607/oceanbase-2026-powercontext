export interface TextChunk {
  text: string;
  charStart: number;
  charEnd: number;
}

export interface ChunkOptions {
  maxChars?: number;
  overlap?: number;
}

const BREAK_CHARS = new Set(["\n", "。", "！", "？", "；", ".", "!", "?", ";", "，", ",", " "]);

function normaliseLineEndings(text: string) {
  return text.replace(/\r\n?/g, "\n").replace(/\u0000/g, "");
}

/**
 * Character-window chunker tuned for Chinese + English mixed notes.
 * Every chunk is an exact substring of the source, so character offsets can
 * drive the "show original" view without approximation.
 */
export function chunkText(input: string, options: ChunkOptions = {}): TextChunk[] {
  const text = normaliseLineEndings(input);
  const maxChars = Math.max(120, Math.min(1200, options.maxChars ?? 380));
  const overlap = Math.max(0, Math.min(Math.floor(maxChars / 2), options.overlap ?? 60));
  const chunks: TextChunk[] = [];
  let start = 0;

  while (start < text.length) {
    while (start < text.length && /\s/.test(text[start])) start += 1;
    if (start >= text.length) break;
    let end = Math.min(text.length, start + maxChars);
    if (end < text.length) {
      const floor = start + Math.floor(maxChars * 0.55);
      for (let i = end - 1; i >= floor; i -= 1) {
        if (BREAK_CHARS.has(text[i])) {
          end = i + 1;
          break;
        }
      }
    }
    if (end <= start) end = Math.min(text.length, start + maxChars);
    const raw = text.slice(start, end);
    const leading = raw.length - raw.trimStart().length;
    const trailing = raw.length - raw.trimEnd().length;
    const trimmed = raw.trim();
    if (trimmed) {
      chunks.push({
        text: trimmed,
        charStart: start + leading,
        charEnd: end - trailing,
      });
    }
    if (end >= text.length) break;
    const next = Math.max(start + 1, end - overlap);
    start = next;
    while (start < end && /\s/.test(text[start])) start += 1;
  }
  return chunks;
}

export function makeEmbeddingInput(title: string, chunk: string) {
  const cleanTitle = title.trim().slice(0, 120);
  return cleanTitle ? `${cleanTitle}\n${chunk}` : chunk;
}

export function pickDocumentTitle(fileName: string, content: string) {
  const fromFile = fileName.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").trim();
  const markdownHeading = content.match(/^\s{0,3}#\s+(.{2,80})$/m)?.[1]?.trim();
  if (markdownHeading) return markdownHeading;
  const firstLine = content
    .split("\n")
    .map((line) => line.trim())
    .find((line) => line.length >= 4 && line.length <= 60 && !line.startsWith("<"));
  return (fromFile || firstLine || "未命名文档").slice(0, 120);
}