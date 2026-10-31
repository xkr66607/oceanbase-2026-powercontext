import json
import re

STOP = frozenset([
    "老陈", "客人", "玩家", "老板", "你还", "还记", "记得", "的吗", "什么",
    "标记", "在哪", "哪里", "具体", "东西", "那件", "件东", "之前", "前托",
    "托你", "保管", "藏在",
])
FACT_CUES = ("藏", "埋", "放", "塞", "贴", "包", "裹", "暗号", "坦白", "实话", "告诉你", "是我")


def _norm(s):
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "", s or "")


def _grams(s):
    x = _norm(s)
    g = set()
    for i in range(len(x) - 1):
        bg = x[i:i + 2]
        if bg not in STOP:
            g.add(bg)
    return g


def _is_question(q):
    q = (q or "").strip()
    if q.endswith("吗") or q.endswith("\uff1f") or q.endswith("?"):
        return True
    return "还记得" in q or "托你保管" in q


def _extract(q):
    d = {}
    m = re.search(r"(?:把|将)([^\uff0c\u3002\uff1b]{1,16}?)(?:藏|埋|放|塞|挂|系|绑|吊|搁|掖|插|钉|锁)", q)
    if m:
        d["物品"] = m.group(1).strip()
    m = re.search(r"(?:藏|埋|放|塞|挂|系|绑|吊|搁|掖|插|钉|锁)(?:在|到|进|于)([^\uff0c\u3002\uff1b]{2,24})", q)
    if m:
        d["位置"] = m.group(1).strip()
    for clause in re.split(r"[\uff0c\u3002\uff1b]", q):
        c = clause.strip()
        # 放置小句（含"把/将"或本身就是位置）不算标记
        if ("\u628a" in c) or ("\u5c06" in c) or (d.get("位置") and c == d["位置"]):
            continue
        if any(k in c for k in ("贴", "包", "裹", "盖", "系", "画", "写", "缠", "绑", "拴", "刻", "雕", "挂", "镶", "绣")):
            d["标记"] = c
            break
    m = re.search(r"暗号是[\u300c\"\u201c]([^\u300d\"\u201d]{1,24})[\u300d\"\u201d]", q)
    if m:
        d["暗号"] = m.group(1).strip()
    return d


def _covered(reply, value):
    vg = _grams(value)
    if not vg:
        return True
    return bool(_grams(reply) & vg)


def _compose(a):
    parts = []
    if a.get("物品"):
        parts.append(a["物品"] + "就在" + (a.get("位置") or "老地方"))
    elif a.get("位置"):
        parts.append("东西就在" + a["位置"])
    if a.get("标记"):
        parts.append(a["标记"])
    if a.get("暗号"):
        parts.append("暗号是「" + a["暗号"] + "」")
    body = "\uff0c".join(parts) if parts else "我记得这事儿"
    return "你当我不记事？" + body + "。"


def main(reply, query, ledger, evidence, attrs, mode, has_evidence, ambiguous, conv_id) -> dict:
    q = (query or "").strip()
    r0 = (reply or "").strip()
    try:
        a = json.loads(attrs or "{}")
    except Exception:
        a = {}
    if not isinstance(a, dict):
        a = {}

    is_q = _is_question(q)
    extracted = _extract(q)
    cue = bool(extracted) or any(k in q for k in ("坦白", "实话", "告诉你", "是我", "记着", "暗号"))
    should = (not is_q) and len(q) >= 8 and ("我" in q) and cue

    if has_evidence and a:
        # 回忆类回答一律由账本确定性生成：模型只负责非回忆类对话，
        # 避免"四点都提到、再附加编造细节"仍被放行。
        rep = _compose(a)
    elif has_evidence:
        if len(_grams(r0) & _grams(evidence)) < 2:
            rep = "「" + evidence[:120] + "」——这话我可记着呢。"
        else:
            rep = r0
    elif ambiguous:
        rep = "我账本上记着好几桩，你说的是哪一件？先给我个准话。"
    elif should:
        rep = "行，这事儿我给你记在账本上了——" + q[:60]
    else:
        rep = "这事儿我账本上没记，你别蒙我。"

    if not rep:
        rep = "这事儿我账本上没记，你别蒙我。"

    mem = ""
    if should:
        src = conv_id or "-"
        ts = "00000000T000000"
        try:
            import datetime
            ts = datetime.datetime.now().strftime("%Y%m%dT%H%M%S")
        except Exception:
            ts = "00000000T000000"
        if extracted:
            mem = "【托付】物品={}\uff5c位置={}\uff5c标记={}\uff5c暗号={}\uff5c来源会话={}\uff5c记录时间={}\uff5c原话={}".format(
                extracted.get("物品", ""), extracted.get("位置", ""),
                extracted.get("标记", ""), extracted.get("暗号", ""), src, ts, q)
        else:
            mem = "客人对老陈说：" + q + "\uff5c来源会话=" + src + "\uff5c记录时间=" + ts

    return {
        "reply": rep,
        "memory": mem,
        "should_remember": bool(mem),
        "hit": (evidence or "")[:200],
        "raw": r0,
        "mode": mode or "none",
    }