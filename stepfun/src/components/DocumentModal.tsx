import { useEffect, useState } from "react";
import { api, type DocumentDetail } from "../lib/api";
import { formatBytes } from "../lib/files";
import { formatDate, formatNumber } from "../lib/text";
import { Modal } from "./Modal";
import { DatabaseIcon, FileIcon } from "./Icons";

export function DocumentModal({
  open,
  kbId,
  documentId,
  focusChunkIndex,
  initial,
  onClose,
}: {
  open: boolean;
  kbId: string | null;
  documentId: string | null;
  focusChunkIndex?: number | null;
  initial?: DocumentDetail | null;
  onClose: () => void;
}) {
  const [document, setDocument] = useState<DocumentDetail | null>(initial ?? null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open || !documentId || !kbId) return;
    if (initial && initial.id === documentId) {
      setDocument(initial);
      setError(null);
      return;
    }
    let cancelled = false;
    setDocument(initial && initial.id === documentId ? initial : null);
    setLoading(true);
    setError(null);
    api
      .getDocument(kbId, documentId)
      .then(({ document: next }) => {
        if (!cancelled) setDocument(next);
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, documentId, kbId, initial]);

  useEffect(() => {
    if (!open || !document || focusChunkIndex == null) return;
    const handle = window.setTimeout(() => {
      window.document
        .querySelector<HTMLElement>(".document-content mark")
        ?.scrollIntoView({ block: "center", behavior: "smooth" });
    }, 120);
    return () => window.clearTimeout(handle);
  }, [open, document, focusChunkIndex]);

  const focusChunk =
    document && focusChunkIndex != null
      ? document.chunks.find((chunk) => chunk.chunkIndex === focusChunkIndex)
      : undefined;

  return (
    <Modal open={open} title={document?.title ?? "文档原文"} eyebrow="SOURCE TEXT · seekdb" onClose={onClose} wide>
      {loading ? <div className="skeleton-block" /> : null}
      {error ? <div className="callout callout-error">{error}</div> : null}
      {document ? (
        <div className="document-view">
          <div className="document-meta">
            <span>
              <FileIcon /> {document.sourceName}
            </span>
            <span>{formatBytes(document.sizeBytes)}</span>
            <span>{formatNumber(document.chunkCount)} 个分块</span>
            <span>{formatDate(document.importedAt)}</span>
            <span className="mono">{document.id.slice(0, 18)}…</span>
          </div>
          <div className="document-note">
            <DatabaseIcon /> 原文、向量与字符区间均存于本机 seekdb。
            {focusChunk ? ` 当前高亮第 ${focusChunk.chunkIndex + 1} 个命中分块。` : " 全文如下。"}
          </div>
          <div className="document-content">
            {focusChunk ? (
              <>
                {document.content.slice(0, focusChunk.charStart)}
                <mark>{document.content.slice(focusChunk.charStart, focusChunk.charEnd)}</mark>
                {document.content.slice(focusChunk.charEnd)}
              </>
            ) : (
              document.content
            )}
          </div>
        </div>
      ) : null}
    </Modal>
  );
}