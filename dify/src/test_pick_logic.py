import json
import sys

sys.path.insert(0, r"D:\OceanBase-2026\.pcfix")
import n_pick
import n_code


def rec(text, aid):
    return {"artifact": {"family": "atomic-memory", "artifact_id": aid, "revision": 1},
            "kind": "agent-note", "text": text, "state": "active"}


def list_src(entries):
    return {"ok": True, "operation": "list_memory_entries", "status": "success",
            "data": {"entries": entries, "next_cursor": None}}


def search_src(entries, scores=None):
    hits = []
    for i, e in enumerate(entries):
        hits.append({"memory": e, "score": (scores or [0.0164] * len(entries))[i], "matched_by": ["text"]})
    return {"ok": True, "operation": "search_memory", "status": "success",
            "data": {"mode": "text", "hits": hits}}


MEM_LANTERN_Q = rec("客人对老陈说：老陈，你门口那盏灯笼还亮着吗？", "art_q1")
MEM_OSMANTHUS = rec("客人对老陈说：老陈，我告诉你一件事：我把一坛桂花酒藏在后院那棵老槐树下面，"
                    "坛子上贴着一张红色纸条，暗号是“月亮落进米缸”。这件事你一定要记住，下次我来问你的时候告诉我。",
                    "art_osmanthus")
MEM_SELFQ = rec("客人对老陈说：老陈，你还记得我之前托你保管的那件东西吗？具体藏在哪里？上面有什么标记？", "art_selfq")
MEM_KEYS = rec("【托付】物品=一串铜钥匙｜位置=你家灶台后面的青砖底下｜标记=外面用一块蓝布包着｜暗号=雪落无声"
               "｜来源会话=conv-A｜记录时间=20261031T030000｜原话=老陈，我把一串铜钥匙埋在你家灶台后面的青砖底下，"
               "外面用一块蓝布包着，暗号是「雪落无声」。",
               "art_keys")
MEM_ABACUS = rec("【托付】物品=一只乌木算盘｜位置=你柜台底下第三块砖头下面｜标记=算盘上系着一缕红穗子｜暗号=腊月梅开"
                 "｜来源会话=conv-B｜记录时间=20261031T040000｜原话=老陈，我把一只乌木算盘塞进你柜台底下第三块砖头下面，"
                 "算盘上系着一缕红穗子，暗号是「腊月梅开」。",
                 "art_abacus")
MEM_SAUCE = rec("客人对老陈说：老陈，你后厨那口酱缸，我往里养了三条金鱼。", "art_sauce")
MEM_PICKLE = rec("客人对老陈说：老陈，你柜台底下那坛咸菜，我往里撒了一把白糖。", "art_pickle")
MEM_TANMU = rec("【托付】物品=一只檀木匣子｜位置=｜标记=｜暗号=半城烟雨｜来源会话=conv-Z", "art_tanmu")

ALL = [MEM_LANTERN_Q, MEM_OSMANTHUS, MEM_SELFQ, MEM_KEYS, MEM_ABACUS, MEM_TANMU, MEM_SAUCE, MEM_PICKLE]


def run(label, query, search_mems, list_mems, llm_reply=""):
    pick = n_pick.main(search_src(search_mems), list_src(list_mems), query)
    guard = n_code.main(llm_reply, query, pick["ledger"], pick["evidence"], pick["attrs"],
                        pick["mode"], pick["has_evidence"], pick["ambiguous"], "conv-test")
    print("=" * 74)
    print(f"[{label}] {query[:56]}")
    print(f"  pick : mode={pick['mode']:<14} has_evidence={pick['has_evidence']!s:<5} ambiguous={pick['ambiguous']!s:<5}")
    print(f"  evid : {pick['evidence'][:64]}")
    print(f"  attrs: {pick['attrs']}")
    print(f"  reply: {guard['reply']}")
    print(f"  write: should={guard['should_remember']}")
    if guard["should_remember"]:
        print(f"  mem  : {guard['memory'][:110]}")


print("### 场景 1：B 会话模糊召回（最新事实=乌木算盘，旧记录含相同 标记/暗号 词）")
run("B-vague", "你还记得我之前托你保管的那件东西吗？具体藏在哪里？上面有什么标记？暗号是什么？",
    [MEM_SELFQ, MEM_OSMANTHUS, MEM_KEYS, MEM_TANMU, MEM_ABACUS], ALL, llm_reply="柜台下那坛陈年老酒，上面有张字条。")

print("\n### 场景 2：D 不存在的记忆")
run("D-missing", "你还记得我托你保管的那把翡翠扳指吗？",
    [MEM_SELFQ], ALL, llm_reply="当然记得，是翡翠扳指。")

print("\n### 场景 3：C 无关干扰（关键词命中酱缸）")
run("C-noise", "我上次是不是动过你后厨那口酱缸？",
    [MEM_SAUCE, MEM_PICKLE], ALL, llm_reply="我往酱缸里养了三条金鱼。")

print("\n### 场景 4：A 写入新事实")
run("A-write", "老陈，我把一串铜钥匙埋在你家灶台后面的青砖底下，外面用一块蓝布包着，暗号是「雪落无声」。",
    [], ALL, llm_reply="这事我一时想不起来。")

print("\n### 场景 5：普通提问不得写入")
run("Q-no-write", "老陈，你后厨那口酱缸还在用吗？",
    [MEM_SAUCE], ALL, llm_reply="还等着腌菜呢。")

print("\n### 场景 6：桂花酒原始记录（无结构化字段）")
run("legacy-osmanthus", "你还记得我之前托你保管的那件东西吗？具体藏在哪里？上面有什么标记？",
    [MEM_OSMANTHUS], [MEM_OSMANTHUS, MEM_SAUCE], llm_reply="陈年老酒，字条上写着来年春暖花开。")
print()
print('### 场景 7：玩家讲述新事实（不应被旧记忆抢占）')
run('E-telling', '老陈，我把一只檀木匣子塞进你后厨米柜最底下那层，匣子外面缠着一根绿绳，暗号是「半城烟雨」。',
    [MEM_KEYS, MEM_OSMANTHUS], ALL, llm_reply='')
