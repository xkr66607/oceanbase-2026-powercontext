"""Weekly digest generated from seekdb evidence plus PowerContext memories."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta

from .db import db
from .memory import KIND_LABELS, powercontext


def _short(text: str, limit: int = 120) -> str:
    flat = " ".join((text or "").split())
    return flat[:limit] + ("…" if len(flat) > limit else "")


def _citation_line(citations: list[dict]) -> str:
    if not citations:
        return ""
    refs = []
    for item in citations[:3]:
        refs.append(f"《{item.get('title', '未命名')}》{item.get('heading', '')}")
    return "；".join(refs)


def build_digest(days: int = 7) -> dict:
    days = max(1, min(days, 90))
    since = (datetime.now() - timedelta(days=days)).replace(microsecond=0)

    with db.cursor() as cur:
        cur.execute(
            "SELECT id, question, answer_md, citations, created_at FROM queries "
            "WHERE created_at >= %s ORDER BY created_at ASC",
            (since,),
        )
        queries = cur.fetchall()
        cur.execute(
            "SELECT id, title, collection, created_at, char_count FROM documents "
            "WHERE created_at >= %s ORDER BY created_at ASC",
            (since,),
        )
        documents = cur.fetchall()
        cur.execute("SELECT COUNT(*) AS n FROM chunks")
        chunk_count = int(cur.fetchone()["n"])

    try:
        memories = powercontext.list_memories(limit=100)
        memory_error = None
    except Exception as exc:  # memory outage must not block the digest
        memories = []
        memory_error = str(exc)

    by_kind = Counter(item.get("kind", "note") for item in memories)
    collections = Counter(doc["collection"] for doc in documents)
    weak = [item for item in memories if item.get("kind") == "weakness"]
    open_items = [item for item in memories if item.get("kind") == "open_question"]
    progress = [item for item in memories if item.get("kind") == "progress"]
    topics = [item for item in memories if item.get("kind") == "topic"]

    start_label = since.strftime("%Y-%m-%d")
    end_label = datetime.now().strftime("%Y-%m-%d")
    lines: list[str] = [
        f"# 学习周报 · {start_label} → {end_label}",
        "",
        "> 由「溯源 SourceTrail」根据 seekdb 中本周的资料与问答、以及 PowerContext 中的长期记忆自动汇总；",
        "> 每条结论都能回到资料库中的原文。",
        "",
        "## 一、本周概览",
        "",
        f"- 新增资料 **{len(documents)}** 篇，资料库累计 **{chunk_count}** 个证据块。",
        f"- 完成带出处的问答 **{len(queries)}** 次。",
        f"- PowerContext 中活跃记忆 **{len(memories)}** 条（薄弱点 {by_kind.get('weakness', 0)} · 待解决 {by_kind.get('open_question', 0)} · 进度 {by_kind.get('progress', 0)}）。",
    ]
    if collections:
        lines.append(
            "- 本周投入最多的方向：" + "、".join(f"{name}（{count} 篇）" for name, count in collections.most_common(3))
        )
    lines.append("")

    lines += ["## 二、读过的资料", ""]
    if documents:
        lines += ["| 资料 | 集合 | 入库时间 | 字数 |", "| --- | --- | --- | --- |"]
        for doc in documents:
            lines.append(
                f"| 《{doc['title']}》 | {doc['collection']} | "
                f"{doc['created_at'].strftime('%m-%d %H:%M')} | {doc['char_count']} |"
            )
    else:
        lines.append("_本周没有新增资料。_")
    lines.append("")

    lines += ["## 三、已解决的问题（带出处）", ""]
    if queries:
        for index, row in enumerate(queries, start=1):
            try:
                citations = json.loads(row["citations"] or "[]")
            except json.JSONDecodeError:
                citations = []
            lines.append(f"### {index}. {row['question']}")
            lines.append("")
            lines.append(_short(row["answer_md"], 180))
            refs = _citation_line(citations)
            if refs:
                lines.append("")
                lines.append(f"出处：{refs}")
            lines.append("")
    else:
        lines.append("_本周没有问答记录。_")
        lines.append("")

    lines += ["## 四、仍待解决", ""]
    unresolved = open_items or weak
    if unresolved:
        for item in unresolved[:8]:
            label = KIND_LABELS.get(item.get("kind", ""), item.get("kind", ""))
            lines.append(f"- **{label}**：{item['text']}")
    else:
        lines.append("- 暂无记录的待办；可以在「提问」页把没弄懂的问题保存成记忆。")
    lines.append("")

    lines += ["## 五、下周建议", ""]
    suggestions = []
    if weak:
        suggestions.append(f"先补「{_short(weak[0]['text'], 40)}」，它是你标记最多的薄弱点。")
    if topics:
        suggestions.append(f"沿着「{_short(topics[0]['text'], 40)}」继续读 1-2 篇新资料，并入库。")
    if queries:
        suggestions.append("把本周问答里引用次数最多的资料重读一遍，补充自己的批注。")
    if not suggestions:
        suggestions.append("先导入一批课程笔记或论文，再开始第一次带出处的问答。")
    lines += [f"- {item}" for item in suggestions]
    lines.append("")

    if progress:
        lines += ["## 附：学习进度记忆", ""]
        for item in progress[:5]:
            lines.append(f"- {item['text']}")
        lines.append("")

    if memory_error:
        lines += ["", f"> 注意：生成周报时 PowerContext 不可用（{memory_error}），记忆相关章节为空。"]

    markdown = "\n".join(lines)
    return {
        "markdown": markdown,
        "stats": {
            "days": days,
            "documents": len(documents),
            "queries": len(queries),
            "chunks": chunk_count,
            "memories": len(memories),
            "by_kind": dict(by_kind),
            "memory_error": memory_error,
        },
        "since": since.isoformat(timespec="seconds"),
    }