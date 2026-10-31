import type { SearchHit } from "../lib/api";
import { highlightText, formatMs } from "../lib/text";
import { DatabaseIcon, FileIcon } from "./Icons";

export function ResultList({
  hits,
  terms,
  rank,
  timings,
  onOpen,
}: {
  hits: SearchHit[];
  terms: string[];
  rank: "rrf" | "cosine" | "none";
  timings: { seekdbMs: number; totalMs: number } | null;
  onOpen: (hit: SearchHit) => void;
}) {
  if (!hits.length) return null;
  const maxScore = Math.max(...hits.map((hit) => hit.score ?? 0), 0.000001);
  return (
    <section className="results-section" aria-live="polite">
      <div className="section-heading results-heading">
        <div>
          <div className="eyebrow">RETRIEVED FROM SEEKDB</div>
          <h2>检索结果</h2>
        </div>
        <div className="result-timing">
          <span className="rank-pill">{rank === "rrf" ? "RRF 融合" : "余弦近邻"}</span>
          <span>seekdb {formatMs(timings?.seekdbMs)}</span>
        </div>
      </div>
      <div className="result-list">
        {hits.map((hit, index) => {
          const ratio = hit.score && maxScore ? Math.max(0.06, hit.score / maxScore) : 0.1;
          return (
            <article className="result-card" key={hit.id}>
              <div className="result-rank">{String(index + 1).padStart(2, "0")}</div>
              <div className="result-main">
                <div className="result-title-row">
                  <button className="result-title" onClick={() => onOpen(hit)}>
                    {hit.title}
                  </button>
                  <span className="score">{hit.score == null ? "–" : hit.score.toFixed(4)}</span>
                </div>
                <div className="result-meta">
                  <span>
                    <FileIcon /> {hit.sourceName}
                  </span>
                  <span>分块 {hit.chunkIndex + 1}</span>
                  <span className="mono">
                    {hit.charStart}–{hit.charEnd}
                  </span>
                  <span className="result-db">
                    <DatabaseIcon /> seekdb
                  </span>
                </div>
                <p className="result-snippet">
                  {highlightText(hit.text, terms).map((part, partIndex) =>
                    part.match ? (
                      <mark key={`${partIndex}-${part.text}`}>{part.text}</mark>
                    ) : (
                      <span key={`${partIndex}-${part.text}`}>{part.text}</span>
                    ),
                  )}
                </p>
                <div className="score-track" aria-hidden="true">
                  <span style={{ width: `${Math.round(ratio * 100)}%` }} />
                </div>
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}