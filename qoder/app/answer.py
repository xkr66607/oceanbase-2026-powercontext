"""Answer composition.

The default answer is extractive on purpose: every sentence comes from an
indexed chunk, so a reviewer can click a citation and land on the source.
An optional OpenAI-compatible chat model can rewrite the evidence into a
smoother answer; citations are still validated and the extractive answer is
used whenever the model is missing or returns uncited text.
"""

from __future__ import annotations

import re

import httpx

from . import embedding
from .config import settings
from .text import relevance, split_sentences, token_weights

QUESTION_RE = re.compile(r"^(写出|解释|给定|为什么|如何|简述|试述|说明|比较|列举|计算)|[？?]\s*$")
DEFINITION_HINTS = ("公式", "定义为", "是指", "称为", "也就是", "=", "等于", "核心是", "本质")
META_OPENERS = ("目标", "实验目的", "说明", "时间", "参会", "背景", "注：", "固定参数", "本文")
TABLE_HINTS = ("部署形态", "向量能力", "适配度", "Recall@10", "P99", "备注")


def _query_flags(question: str) -> dict[str, bool]:
    return {
        "why": bool(re.search(r"为什么|为何|原因|理由", question)),
        "how": bool(re.search(r"怎么|如何|怎样|方法|步骤|做法", question)),
        "what": bool(re.search(r"哪些|什么|哪几|是什么|多少", question)),
        "param": bool(re.search(r"参数|配置|选型|选哪|选择|设置", question)),
        "decision": bool(re.search(r"定了|决定|结论|方案|评审", question)),
    }


def _sentence_score(relevance: float, sentence: str, rank: int, position: int, flags: dict[str, bool]) -> float:
    score = relevance * 1.8
    score += max(0.0, 0.32 - rank * 0.03)
    if position < 2:
        score += 0.04
    if any(hint in sentence for hint in DEFINITION_HINTS):
        score += 0.12
    if flags["why"] and any(word in sentence for word in ("因为", "由于", "是为了", "防止", "原因", "导致", "避免")):
        score += 0.25
    if flags["how"] and any(word in sentence for word in ("通过", "方法", "步骤", "做法", "采用", "使用", "就是", "可以")):
        score += 0.18
    if flags["what"] and any(word in sentence for word in ("包括", "分为", "指", "是", "有")):
        score += 0.12
    if flags["param"] and any(word in sentence for word in ("建议", "默认", "定为", "选择", "取", "设置为", "配置")):
        score += 0.2
    if flags["decision"] and any(word in sentence for word in ("结论", "决定", "采用", "确定", "方案", "定了")):
        score += 0.2
    if re.search(r"\d", sentence) and any(unit in sentence for unit in ("ms", "%", "倍", "个百分点", "篇", "块")):
        score += 0.05
    if sentence.startswith("结论"):
        score += 0.45
    if sentence.startswith("备选"):
        score -= 0.2
    if "作为主存储" in sentence or "推荐" in sentence[:24]:
        score += 0.3
    if sentence.startswith(META_OPENERS):
        score -= 0.5
    if len(sentence) < 18:
        score -= 0.15
    if QUESTION_RE.search(sentence):
        score -= 0.4
    return score


def _memory_hints(question: str, memories: list[dict]) -> list[dict]:
    tokens = {token for token in embedding.analyze(question) if len(token) >= 2}
    hints = []
    for memory in memories:
        text = memory.get("text", "")
        kind = memory.get("kind") or ""
        if kind not in {"weakness", "preference", "topic", "progress", "open_question", "note"}:
            kind = ""
            for prefix, name in (("薄弱点", "weakness"), ("用户偏好", "preference"), ("偏好", "preference"),
                                 ("研究方向", "topic"), ("学习进度", "progress"), ("待解决", "open_question")):
                if text.startswith(prefix):
                    kind = name
                    break
        if kind in {"progress", "open_question"}:
            continue
        overlap = len(tokens & set(embedding.analyze(text)))
        if overlap >= 3 or (kind == "weakness" and overlap >= 2):
            hints.append({**memory, "kind": kind, "overlap": overlap})
    hints.sort(key=lambda item: item["overlap"], reverse=True)
    return hints[:2]


def compose_answer(
    question: str,
    results: list[dict],
    memories: list[dict],
    idf: dict[str, int] | None = None,
    n_chunks: int = 0,
) -> dict:
    if not results:
        return {
            "answer": (
                "**没有检索到可引用的原文。**\n\n"
                "可以尝试：换一个更具体的问法、在资料库补充相关文档，或清除资料范围筛选后重试。"
            ),
            "citations": [],
            "method": "no-evidence",
            "memory_hints": [],
        }

    weights, total_weight = token_weights(question, idf, n_chunks)
    flags = _query_flags(question)
    citations: list[dict] = []

    # Score every sentence once, then pick one key sentence and a short list of
    # supporting sentences.  Exercise questions ("写出……") are penalised
    # because they look relevant but never answer anything.
    candidates: list[dict] = []
    for result in results:
        for position, sentence in enumerate(split_sentences(result["content"])):
            rel = relevance(weights, total_weight, sentence)
            candidates.append(
                {
                    "result": result,
                    "sentence": sentence,
                    "position": position,
                    "relevance": rel,
                    "score": _sentence_score(rel, sentence, result["rank"], position, flags),
                }
            )
    candidates.sort(key=lambda item: item["score"], reverse=True)

    used_sentences: set[str] = set()
    used_chunks: dict[int, int] = {}
    bullets: list[str] = []

    # Evidence-first presentation: no single "AI conclusion" sentence that can
    # overstate the source.  Five short quotes, at most two per chunk, each
    # carrying its citation number.
    for candidate in candidates:
        if len(bullets) >= 5:
            break
        sentence = candidate["sentence"]
        if sentence.startswith(META_OPENERS):
            continue
        if sum(hint in sentence for hint in TABLE_HINTS) >= 2:
            continue
        if re.search(r"\S\s{2,}\S", sentence):
            continue
        result = candidate["result"]
        if candidate["relevance"] < 0.05 and result["id"] != results[0]["id"]:
            continue
        sentence_key = sentence[:60]
        if sentence_key in used_sentences:
            continue
        if used_chunks.get(result["id"], 0) >= 2:
            continue
        used_sentences.add(sentence_key)
        used_chunks[result["id"]] = used_chunks.get(result["id"], 0) + 1
        bullets.append(f"{len(bullets) + 1}. {sentence} [{result['rank']}]")

    if not bullets:
        if candidates:
            fallback = candidates[0]
            bullets.append(f"1. {fallback['sentence']} [{fallback['result']['rank']}]")
        else:
            bullets.append("1. 检索到的段落与问题的字面重合度都很低，建议换一个更具体的问法。")

    for result in results:
        citations.append(
            {
                "index": result["rank"],
                "chunk_id": result["id"],
                "doc_id": result["doc_id"],
                "title": result["title"],
                "heading": result["heading"],
                "collection": result["collection"],
                "source_type": result["source_type"],
                "snippet": result["snippet"],
                "rrf": result["rrf"],
                "ranks": result["ranks"],
            }
        )

    doc_count = len({item["doc_id"] for item in results})
    hints = _memory_hints(question, memories)
    lead = (
        f"**证据摘要**：围绕「{question}」，在 **{doc_count}** 篇资料中找到 "
        f"**{len(bullets)}** 条可核对原文（按相关度排序）："
    )
    body = "\n".join(bullets)
    footer = (
        "\n\n> 以上每一句都来自入库原文，未做改写；点击证据卡片可展开上下文与出处。"
        " 方括号里的数字是证据编号，对应向量 + ngram 全文 + 结构化过滤融合后的排序。"
    )
    memory_note = ""
    if hints:
        first = hints[0]
        memory_note = (
            f"\n\n**记忆提示**：你在 PowerContext 中记录过「{first['text'][:60]}…」，"
            f"这条与当前问题相关，建议结合证据 [1] 一起复习。"
        )

    answer = f"{lead}\n\n{body}{footer}{memory_note}"
    return {
        "answer": answer,
        "citations": citations,
        "method": "extractive",
        "memory_hints": hints,
        "sentence_count": len(bullets),
    }


def _llm_prompt(question: str, results: list[dict]) -> list[dict]:
    evidence = []
    for result in results:
        evidence.append(
            f"[{result['rank']}]《{result['title']}》· {result['heading'] or '正文'}\n{result['content'][:900]}"
        )
    system = (
        "你是「溯源」学习助手。只能使用下面编号的原文证据回答，禁止补充证据之外的知识。"
        "每个要点末尾必须标注来源编号，例如 [1]。如果证据不足，直接说证据不足。"
        "用中文输出 Markdown，先给一句结论，再列 2-5 条要点。"
    )
    user = "问题：" + question + "\n\n证据：\n" + "\n\n".join(evidence)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def llm_answer(question: str, results: list[dict]) -> str | None:
    if not settings.llm_enabled:
        return None
    url = f"{settings.llm_api_base}/chat/completions"
    payload = {
        "model": settings.llm_model,
        "temperature": 0.2,
        "messages": _llm_prompt(question, results),
    }
    headers = {"Content-Type": "application/json"}
    if settings.llm_api_key:
        headers["Authorization"] = f"Bearer {settings.llm_api_key}"
    try:
        with httpx.Client(timeout=45, trust_env=False) as client:
            resp = client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"].strip()
    except Exception:
        return None
    if not content or not re.search(r"\[\d+\]", content):
        return None
    return content