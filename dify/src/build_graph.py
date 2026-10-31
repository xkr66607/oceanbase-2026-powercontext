"""Build the fixed Chatflow graph from the current online draft, without touching Dify."""
import copy
import json
import pathlib

AUDIT = pathlib.Path("/home/xkr/work/audit")
FIX = pathlib.Path("/home/xkr/work/fix")

draft = json.loads((AUDIT / "draft.json").read_text(encoding="utf-8"))
graph = draft["graph"]
nodes = {n["id"]: n for n in graph["nodes"]}

pick_code = (FIX / "n_pick.py").read_text(encoding="utf-8")
guard_code = (FIX / "n_code.py").read_text(encoding="utf-8")

if set(nodes) != {"n_start", "n_search", "n_clean", "n_llm", "n_code", "n_gate", "n_remember", "answer"}:
    raise SystemExit("unexpected node set: %s" % sorted(nodes))

X = [80, 400, 720, 1040, 1360, 1680, 2000]
Y = 280


def out_str():
    return {"children": None, "type": "string"}


def out_bool():
    return {"type": "boolean"}


n_ctx = copy.deepcopy(nodes["n_search"])
n_ctx["id"] = "n_ctx"
n_ctx["position"] = {"x": X[2], "y": Y}
n_ctx["positionAbsolute"] = {"x": X[2], "y": Y}
n_ctx["data"]["title"] = "翻账本"
n_ctx["data"]["desc"] = "列出账本里最近的记忆，作为检索的兜底"
n_ctx["data"]["tool_name"] = "pc_memory_list"
n_ctx["data"]["tool_parameters"] = {
    "include_inactive": {"type": "constant", "value": False},
    "limit": {"type": "constant", "value": 100},
}

n_pick = copy.deepcopy(nodes["n_code"])
n_pick["id"] = "n_pick"
n_pick["position"] = {"x": X[3], "y": Y}
n_pick["positionAbsolute"] = {"x": X[3], "y": Y}
n_pick["data"]["title"] = "挑选证据"
n_pick["data"]["desc"] = "合并检索与账本，过滤提问型噪声，按相关性选出唯一证据"
n_pick["data"]["code"] = pick_code
n_pick["data"]["variables"] = [
    {"variable": "raw_search", "value_selector": ["n_search", "json"], "value_type": "array[object]"},
    {"variable": "raw_list", "value_selector": ["n_ctx", "json"], "value_type": "array[object]"},
    {"variable": "query", "value_selector": ["sys", "query"], "value_type": "string"},
]
n_pick["data"]["outputs"] = {
    "ledger": out_str(),
    "evidence": out_str(),
    "attrs": out_str(),
    "mode": out_str(),
    "has_evidence": out_bool(),
    "ambiguous": out_bool(),
}

n_search = copy.deepcopy(nodes["n_search"])
n_search["position"] = {"x": X[1], "y": Y}
n_search["positionAbsolute"] = {"x": X[1], "y": Y}
n_search["data"]["tool_parameters"]["limit"] = {"type": "constant", "value": 8}

n_start = copy.deepcopy(nodes["n_start"])
n_start["position"] = {"x": X[0], "y": Y}
n_start["positionAbsolute"] = {"x": X[0], "y": Y}

n_llm = copy.deepcopy(nodes["n_llm"])
n_llm["position"] = {"x": X[4], "y": Y}
n_llm["positionAbsolute"] = {"x": X[4], "y": Y}
n_llm["data"]["prompt_template"] = [
    {
        "role": "system",
        "text": (
            "你是「老陈」，江湖小酒馆的掌柜，脾气直、记仇、说话冲。\n\n"
            "【账本记录】（唯一可用的事实来源）\n"
            "{{#n_pick.ledger#}}\n\n"
            "【玩家刚说】\n"
            "「{{#sys.query#}}」\n\n"
            "【硬性规则】\n"
            "1. 只能用上面账本里的内容回答，一条记录都不能混搭。\n"
            "2. 物品、地点、标记、暗号必须与账本一字不差，不得改写、不得补充。\n"
            "3. 账本写着「没有相关记录」时，只能回答：这事我账本上没记，你别蒙我。\n"
            "4. 账本写着「多条相似记录」时，只能反问对方到底指哪一件。\n"
            "5. 只输出台词，不要旁白，不要「老陈：」。"
        ),
    },
    {"role": "user", "text": "直接给台词。"},
]

n_code = copy.deepcopy(nodes["n_code"])
n_code["position"] = {"x": X[5], "y": Y}
n_code["positionAbsolute"] = {"x": X[5], "y": Y}
n_code["data"]["code"] = guard_code
n_code["data"]["desc"] = "校验台词是否被证据覆盖；缺失则用证据确定性重写；决定是否写入记忆"
n_code["data"]["variables"] = [
    {"variable": "reply", "value_selector": ["n_llm", "text"], "value_type": "string"},
    {"variable": "query", "value_selector": ["sys", "query"], "value_type": "string"},
    {"variable": "ledger", "value_selector": ["n_pick", "ledger"], "value_type": "string"},
    {"variable": "evidence", "value_selector": ["n_pick", "evidence"], "value_type": "string"},
    {"variable": "attrs", "value_selector": ["n_pick", "attrs"], "value_type": "string"},
    {"variable": "mode", "value_selector": ["n_pick", "mode"], "value_type": "string"},
    {"variable": "has_evidence", "value_selector": ["n_pick", "has_evidence"], "value_type": "boolean"},
    {"variable": "ambiguous", "value_selector": ["n_pick", "ambiguous"], "value_type": "boolean"},
    {"variable": "conv_id", "value_selector": ["sys", "conversation_id"], "value_type": "string"},
]
n_code["data"]["outputs"] = {
    "reply": out_str(),
    "memory": out_str(),
    "should_remember": out_bool(),
    "hit": out_str(),
    "raw": out_str(),
    "mode": out_str(),
}

n_gate = copy.deepcopy(nodes["n_gate"])
n_gate["position"] = {"x": X[6], "y": Y}
n_gate["positionAbsolute"] = {"x": X[6], "y": Y}

n_remember = copy.deepcopy(nodes["n_remember"])
n_remember["position"] = {"x": X[6], "y": Y + 200}
n_remember["positionAbsolute"] = {"x": X[6], "y": Y + 200}

answer = copy.deepcopy(nodes["answer"])
answer["position"] = {"x": X[6] + 320, "y": Y + 100}
answer["positionAbsolute"] = {"x": X[6] + 320, "y": Y + 100}

new_nodes = [n_start, n_search, n_ctx, n_pick, n_llm, n_code, n_gate, n_remember, answer]


def edge(src, tgt, sh="source", th="target"):
    return {
        "id": f"{src}-{sh}-{tgt}-{th}",
        "source": src,
        "sourceHandle": sh,
        "target": tgt,
        "targetHandle": th,
        "type": "custom",
        "data": {"isInIteration": False, "isInLoop": False, "sourceType": "", "targetType": ""},
        "zIndex": 0,
    }


new_edges = [
    edge("n_start", "n_search"),
    edge("n_search", "n_ctx"),
    edge("n_ctx", "n_pick"),
    edge("n_pick", "n_llm"),
    edge("n_llm", "n_code"),
    edge("n_code", "n_gate"),
    edge("n_gate", "n_remember", sh="true"),
    edge("n_gate", "answer", sh="false"),
    edge("n_remember", "answer"),
]

draft["graph"] = {"nodes": new_nodes, "edges": new_edges, "viewport": graph.get("viewport", {"x": 0, "y": 0, "zoom": 1})}

payload = {
    "graph": draft["graph"],
    "features": draft.get("features") or {},
    "environment_variables": draft.get("environment_variables") or [],
    "conversation_variables": draft.get("conversation_variables") or [],
}

(FIX / "payload.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

summary = {
    "nodes": [{"id": n["id"], "type": n["data"].get("type"), "title": n["data"].get("title")} for n in new_nodes],
    "edges": [(e["source"], e["sourceHandle"], e["target"]) for e in new_edges],
}
(FIX / "graph_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False, indent=2))
print("payload_bytes:", len(json.dumps(payload, ensure_ascii=False)))