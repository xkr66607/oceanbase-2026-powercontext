import json
import re

PREFIXES = ("玩家对老陈说：", "客人对老陈说：", "客人说：")
TAILS = ("这件事你一定要记住", "这件事你一定记住", "下次我来问你的时候告诉我")
TUOFU_Q = ("托你", "托付", "保管", "那件东西", "帮我收着", "收着")
RECALL_Q = ("记得", "藏", "埋", "标记", "暗号", "东西", "在哪", "哪儿")
FACT_CUES = ("藏在", "埋在", "放在", "塞在", "藏了", "埋了", "放了", "贴着", "包着", "裹着", "暗号是")
STOP = frozenset([
    "老陈", "客人", "玩家", "老板", "你还", "还记", "记得", "的吗", "什么",
    "标记", "在哪", "哪里", "具体", "东西", "那件", "件东", "之前", "前托",
    "托你", "保管", "藏在",
])


def _clean(t):
    t = (t or "").strip()
    for p in PREFIXES:
        if t.startswith(p):
            t = t[len(p):]
            break
    for mk in TAILS:
        i = t.find(mk)
        if i > 0:
            t = t[:i]
    return t.strip(" \uff0c\u3002\uff1b\u3001")


def _rec(o, out):
    if isinstance(o, dict):
        s = o.get("text")
        if isinstance(s, str) and s.strip():
            aid = ""
            a = o.get("artifact")
            if isinstance(a, dict):
                aid = a.get("artifact_id") or ""
            out.append({"text": s, "id": aid})
        for v in o.values():
            _rec(v, out)
    elif isinstance(o, list):
        for v in o:
            _rec(v, out)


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


def _is_question(t):
    t = (t or "").strip()
    return t.endswith("吗") or t.endswith("\uff1f") or t.endswith("?") or "还记得" in t


def _is_fact(t):
    return any(c in t for c in FACT_CUES)


def _is_tuofu(t):
    return "【托付】" in (t or "")


def _is_stash(t):
    t = t or ""
    return ("藏在" in t or "埋在" in t or "放在" in t or "塞在" in t) and ("暗号" in t)


def _ts_of(t):
    m = re.search(r"记录时间=(\d{8}T\d{6})", t or "")
    return m.group(1) if m else "0"


def _raw_attrs(t):
    d = {}
    m = re.search(r"(?:把|将)([^\uff0c\u3002\uff1b]{1,16}?)(?:藏|埋|放|塞|挂|系|绑|吊|搁|掖|插|钉|锁)", t or "")
    if m:
        d["物品"] = m.group(1).strip()
    m = re.search(r"(?:藏|埋|放|塞|挂|系|绑|吊|搁|掖|插|钉|锁)(?:在|到|进|于)([^\uff0c\u3002\uff1b]{2,24})", t or "")
    if m:
        d["位置"] = m.group(1).strip()
    for clause in re.split(r"[\uff0c\u3002\uff1b]", t or ""):
        c = clause.strip()
        if ("\u628a" in c) or ("\u5c06" in c) or (d.get("位置") and c == d["位置"]):
            continue
        if any(k in c for k in ("贴", "包", "裹", "盖", "系", "缠", "绑", "拴", "刻", "雕", "挂", "镶", "绣")):
            d["标记"] = c.replace("坛子上", "").strip()
            break
    m = re.search(r"暗号是[\u300c\"\u201c]([^\u300d\"\u201d]{1,24})[\u300d\"\u201d]", t or "")
    if m:
        d["暗号"] = m.group(1).strip()
    return d


def _struct_attrs(t):
    if "物品=" not in (t or ""):
        return {}
    out = {}
    for part in re.split(r"[\uff5c|]", t):
        if "=" in part:
            k, v = part.split("=", 1)
            k = k.replace("【托付】", "").strip()
            if k in ("物品", "位置", "标记", "暗号") and v.strip():
                out[k] = v.strip()
    return out


GENERIC_OBJ = ("东西", "物件", "玩意儿", "宝贝", "事")


def _specific_object(q):
    m = re.search(r"那[个件把坛串张条双块只根支面口]?([^\s\uff0c\u3002\uff1f?]{1,10})", q)
    if not m:
        return ""
    cand = m.group(1)
    for suf in ("吗", "\uff1f", "?", "了", "的", "呢"):
        if cand.endswith(suf):
            cand = cand[:-1]
    if not cand or cand in GENERIC_OBJ or len(cand) <= 2:
        return ""
    return cand


def main(raw_search, raw_list, query) -> dict:
    q = (query or "").strip()
    tuofu_q = any(k in q for k in TUOFU_Q)
    telling = (not _is_question(q)) and any(
        k in q for k in ("我把", "我将", "坦白", "实话", "告诉你", "记着", "塞进", "藏在", "埋在", "放在"))
    recall_q = tuofu_q or any(k in q for k in RECALL_Q) or _is_question(q)

    if telling:
        return {
            "ledger": "【玩家正在讲一件新事，直接记账，无需检索】",
            "evidence": "",
            "attrs": "{}",
            "mode": "telling",
            "has_evidence": False,
            "ambiguous": False,
        }

    pool = []
    _rec(raw_search, pool)
    _rec(raw_list, pool)

    seen = set()
    items = []
    for it in pool:
        c = _clean(it["text"])
        if not c or c in seen:
            continue
        seen.add(c)
        items.append({"text": c, "id": it["id"]})
    items = [x for x in items if not _is_question(x["text"])]

    qg = _grams(q)
    scored = []
    for idx, it in enumerate(items):
        scored.append((len(qg & _grams(it["text"])), idx, it))
    scored.sort(key=lambda x: (-x[0], -x[1]))

    chosen = None
    mode = "none"
    ambiguous = False

    if tuofu_q:
        structured = [x for x in items if _is_tuofu(x["text"])]
        pool_c = structured if structured else [x for x in items if _is_stash(x["text"])]
        obj = _specific_object(q)
        obj_g = _grams(obj) if obj else set()
        if obj:
            hit = [s for s in scored if s[2] in pool_c and s[0] >= 2 and (obj_g & _grams(s[2]["text"]))]
            if hit:
                chosen, mode = hit[0][2], "tuofu_object"
        else:
            if pool_c:
                chosen, mode = sorted(pool_c, key=lambda x: _ts_of(x["text"]))[-1], "tuofu_latest"
    else:
        best = scored[0][0] if scored else 0
        top = [s for s in scored if s[0] == best and best > 0]
        top_ids = {s[2]["id"] or s[2]["text"] for s in top}
        if best >= 2 and len(top_ids) == 1:
            chosen, mode = top[0][2], "matched"
        elif best >= 2 and len(top_ids) > 1:
            ambiguous, mode = True, "ambiguous"
        elif recall_q:
            facts = [x for x in items if _is_fact(x["text"])]
            if len(facts) == 1:
                chosen, mode = facts[0], "only_fact"
            elif len(facts) > 1:
                ambiguous, mode = True, "ambiguous"

    evidence = ""
    attrs = {}
    if chosen:
        evidence = chosen["text"]
        attrs = _struct_attrs(evidence)
        if not attrs and _is_stash(evidence):
            attrs = _raw_attrs(evidence)

    if evidence:
        lines = ["【账本里唯一相关的记录】", evidence]
        if attrs:
            lines.append("【从记录中解析出的事实】")
            for k in ("物品", "位置", "标记", "暗号"):
                if attrs.get(k):
                    lines.append(k + "：" + attrs[k])
        ledger = "\n".join(lines)
    elif ambiguous:
        ledger = "【账本里有多条相似记录，无法确定是哪一条】"
    else:
        ledger = "【账本里没有相关记录】"

    return {
        "ledger": ledger,
        "evidence": evidence,
        "attrs": json.dumps(attrs, ensure_ascii=False),
        "mode": mode,
        "has_evidence": bool(evidence),
        "ambiguous": ambiguous,
    }