export function escapeRegExp(value: string) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function extractHighlightTerms(query: string, keyword = "") {
  const source = `${query} ${keyword}`.normalize("NFKC");
  const terms = new Set<string>();
  const latin = source.match(/[a-zA-Z0-9][a-zA-Z0-9_+.#-]{1,30}/g) ?? [];
  for (const term of latin) terms.add(term.toLowerCase());
  const cjk = source.match(/[\u3400-\u9fff]{2,12}/g) ?? [];
  for (const term of cjk) {
    if (term.length <= 6) terms.add(term);
    else {
      for (let i = 0; i + 4 <= term.length; i += 4) terms.add(term.slice(i, i + 4));
    }
  }
  return Array.from(terms)
    .filter((term) => term.length >= 2)
    .sort((a, b) => b.length - a.length)
    .slice(0, 12);
}

export function highlightText(text: string, terms: string[]) {
  if (!terms.length) return [{ text, match: false }];
  const pattern = new RegExp(`(${terms.map(escapeRegExp).join("|")})`, "gi");
  const parts = text.split(pattern);
  return parts
    .filter((part) => part !== "")
    .map((part) => ({
      text: part,
      match: terms.some((term) => term.toLowerCase() === part.toLowerCase()),
    }));
}

export function formatMs(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value)) return "–";
  if (value < 1) return "<1 ms";
  if (value < 1000) return `${Math.round(value)} ms`;
  return `${(value / 1000).toFixed(2)} s`;
}

export function formatNumber(value: number) {
  return new Intl.NumberFormat("zh-CN").format(value);
}

export function formatDate(timestamp: number) {
  if (!timestamp) return "–";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(timestamp));
}

export function truncate(text: string, max = 180) {
  const clean = text.replace(/\s+/g, " ").trim();
  return clean.length > max ? `${clean.slice(0, max)}…` : clean;
}