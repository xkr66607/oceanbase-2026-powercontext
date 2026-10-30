"""Populate a demo state through the public HTTP API.

The script is idempotent: it only writes a memory when the same text is not
already present.  Use it after a fresh start if you want the screenshots and
the weekly report to look like a real week of study.

    python scripts/demo.py
"""

from __future__ import annotations

import json
import sys

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080"
client = httpx.Client(base_url=BASE, timeout=90, trust_env=False)

MEMORIES = [
    ("topic", "研究方向：RAG 混合检索与证据可追溯问答，重点关注块级引用与离线评测。"),
    ("preference", "回答偏好：先给结论，再列块级出处；不要用没有原文支持的句子。"),
    ("weakness", "薄弱点：RRF 的 k 值如何影响长尾结果、ColBERT 的 token 级存储成本，这两点还没吃透。"),
    ("open_question", "待解决：中文 ngram 全文索引体积偏大，是否改用分词倒排？需要在 5 万块规模上对比。"),
]

QUESTIONS = [
    "RRF 是怎么融合向量和关键词结果的？",
    "HNSW 的 M 和 efSearch 参数应该怎么选？",
    "组会上对混合检索方案定了哪些事？",
]


def main() -> None:
    existing = {item["text"] for item in client.get("/api/memories").json()["items"]}
    for kind, text in MEMORIES:
        if text in existing:
            print("skip memory:", text[:24])
            continue
        response = client.post("/api/memories", json={"kind": kind, "text": text})
        print("memory", response.status_code, kind)

    for question in QUESTIONS:
        data = client.post("/api/ask", json={"question": question}).json()
        print(f"ask: {question} -> {len(data['citations'])} citations, {data['latency_ms']} ms")
        # Save one progress memory and one weakness per demo run.
        client.post("/api/memories/from-answer", json={
            "question": question,
            "kind": "progress",
            "citations": data["citations"][:2],
        })
        print("  saved progress memory")

    digest = client.post("/api/digest", json={"days": 7}).json()
    print("digest:", json.dumps(digest["stats"], ensure_ascii=False))
    print("done")


if __name__ == "__main__":
    main()