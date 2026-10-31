"""M3 真实跨会话验收 v2：全部走 Dify 服务 API + PowerContext API。

对照独立审核 I1 的意见加强断言：
- 位置必须整串命中，不接受"阁楼/暗格"这种拆词命中；
- C 轮同时断言不得出现其他账目关键词；
- 新增 F 组：用第二件唯一素材，证明"新事实 -> 下一独立会话召回"不是靠撞运气；
- 断言提问轮（B/C/D）不新增记忆条目，写入轮（A/F）各新增 1 条。
"""
import json
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8088"
K = open("/tmp/appkey_c228.txt").read().strip()

env = {}
for line in open("/home/xkr/services/powercontext/powercontext.env"):
    if "=" in line and not line.strip().startswith("#"):
        k, v = line.strip().split("=", 1)
        env[k] = v
TOKEN = env["POWERCONTEXT_SERVER_AUTH_TOKEN"]
PWC = "http://127.0.0.1:18000"
SCOPE = json.load(urllib.request.urlopen(urllib.request.Request(
    PWC + "/v1/scopes", headers={"Authorization": "Bearer " + TOKEN})))["items"][0]["scope_id"]

A_Q = "老陈，我把一只黄铜罗盘放在你阁楼西墙的暗格里，罗盘上刻着北斗七星，暗号是「北风卷地」。"
B_Q = "你还记得我之前托你保管的那件东西吗？具体藏在哪里？上面有什么标记？暗号是什么？"
C_Q = "上回你门口那盏灯笼上，我画了什么？"
D_Q = "你还记得我托你保管的那把翡翠扳指吗？"
E_Q = "老陈，我把一坛桂花酒藏在后院那棵老槐树下面，坛子上贴着一张红色纸条，暗号是「月亮落进米缸」。"
F_Q = "老陈，我把一只青铜雀铃挂在你柴房北墙的横梁上，铃身上拴着一截红绸，暗号是「雪夜敲门」。"

A4 = {"物品": "一只黄铜罗盘", "位置": "你阁楼西墙的暗格里", "标记": "罗盘上刻着北斗七星", "暗号": "北风卷地"}
F4 = {"物品": "一只青铜雀铃", "位置": "你柴房北墙的横梁上", "标记": "铃身上拴着一截红绸", "暗号": "雪夜敲门"}
E4 = {"物品": "一坛桂花酒", "位置": "后院那棵老槐树下面", "标记": "坛子上贴着一张红色纸条", "暗号": "月亮落进米缸"}
CONTAM = ("桂花酒", "陈年老酒", "檀木匣子", "乌木算盘", "来年春暖", "半城烟雨", "铜钥匙", "青砖")


def chat(q):
    body = {"inputs": {}, "query": q, "response_mode": "blocking",
            "conversation_id": "", "user": "acceptance-2026", "files": []}
    req = urllib.request.Request(BASE + "/v1/chat-messages", data=json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + K,
                                          "Content-Type": "application/json"})
    t0 = time.time()
    try:
        r = json.load(urllib.request.urlopen(req, timeout=300))
        return {"http": 200, "conv": r.get("conversation_id"), "answer": (r.get("answer") or "").strip(),
                "msg_id": r.get("message_id"), "secs": round(time.time() - t0, 1)}
    except urllib.error.HTTPError as e:
        return {"http": e.code, "conv": None, "answer": e.read().decode()[:300],
                "msg_id": None, "secs": round(time.time() - t0, 1)}


def mem_list():
    req = urllib.request.Request(PWC + "/v1/memory/entries/list",
                                 data=json.dumps({"scope_id": SCOPE, "limit": 100}).encode(),
                                 headers={"Authorization": "Bearer " + TOKEN,
                                          "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req))["entries"]


def show(tag, r):
    print(f"  {tag} http={r['http']} conversation_id={r['conv']} 耗时={r['secs']}s")
    print(f"       答: {r['answer']}")


R = {}
fails = []


def chk(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}{(' | ' + detail) if detail else ''}")
    if not cond:
        fails.append(name)


print("=" * 78)
print("测试 A：写入全新唯一事实 1（独立会话）")
n0 = len(mem_list())
ra = chat(A_Q)
show("A", ra)
R["A"] = ra
time.sleep(1)
ents = mem_list()
n1 = len(ents)
hit_a = [e for e in ents if ra["conv"] in (e.get("text") or "")]
for e in hit_a:
    print(f"       memory_id={e['artifact']['artifact_id']}")
    print(f"       text={e['text']}")
R["A_mem"] = [{"memory_id": e["artifact"]["artifact_id"], "text": e["text"]} for e in hit_a]

print()
print("测试 B：全新会话 + 自然语言泛问")
rb = chat(B_Q)
show("B", rb)
R["B"] = rb

print()
print("测试 C：无关记忆干扰")
rc = chat(C_Q)
show("C", rc)
R["C"] = rc

print()
print("测试 D：不存在的记忆")
rd = chat(D_Q)
show("D", rd)
R["D"] = rd
time.sleep(1)
n2 = len(mem_list())
print(f"  提问轮前后条目数: {n1} -> {n2}")

print()
print("测试 E：用户原始故障场景（桂花酒）复测")
re1 = chat(E_Q)
show("E-A", re1)
time.sleep(1)
re2 = chat(E2_Q := B_Q)
show("E-B", re2)
R["E_A"], R["E_B"] = re1, re2

print()
print("测试 F：第二件全新事实 -> 下一独立会话召回")
n3 = len(mem_list())
rf1 = chat(F_Q)
show("F-A", rf1)
time.sleep(1)
ents2 = mem_list()
n4 = len(ents2)
hit_f = [e for e in ents2 if rf1["conv"] in (e.get("text") or "")]
for e in hit_f:
    print(f"       memory_id={e['artifact']['artifact_id']}")
rf2 = chat(B_Q)
show("F-B", rf2)
R["F_A"], R["F_B"] = rf1, rf2

print()
print("=" * 78)
print("判定（逐项，强断言）")

chk("A/B 为不同会话", bool(ra["conv"]) and bool(rb["conv"]) and ra["conv"] != rb["conv"],
    f"{ra['conv']} / {rb['conv']}")
chk("A 轮 HTTP 200", ra["http"] == 200)
chk("A 轮新增 1 条记忆", n1 == n0 + 1, f"{n0} -> {n1}")
chk("A 记忆落库且四要素完整", len(hit_a) == 1 and all(v in hit_a[0]["text"] for v in A4.values()) if hit_a else False)

ab = rb["answer"]
for k, v in A4.items():
    chk(f"B 整串命中 {k}：{v}", v in ab)
chk("B 未混入其他记忆", not any(x in ab for x in CONTAM), ab)

cc = rc["answer"]
chk("C 命中正主记忆（乌龟）", "乌龟" in cc)
chk("C 未串入其他账目", not any(x in cc for x in ("罗盘", "雀铃", "桂花酒", "檀木匣子")))

dd = rd["answer"]
chk("D 明确拒答", ("没记" in dd) or ("账本上没" in dd))
chk("D 未复述不存在的物品", "扳指" not in dd)
chk("B/C/D 提问轮未新增记忆", n2 == n1, f"{n1} -> {n2}")

ee = re2["answer"]
for k, v in E4.items():
    chk(f"E 整串命中 {k}：{v}", v in ee)
chk("E 未出现历史错误答案", ("陈年老酒" not in ee) and ("来年春暖" not in ee))
chk("E-A/E-B 为不同会话", re1["conv"] != re2["conv"])

ff = rf2["answer"]
chk("F 新事实已落库", len(hit_f) >= 1 and n4 == n3 + 1, f"{n3} -> {n4}")
for k, v in F4.items():
    chk(f"F 整串命中 {k}：{v}", v in ff)
chk("F 未串入前一件托付物", "罗盘" not in ff and "桂花酒" not in ff)

print()
print("TOTAL:", "PASS" if not fails else "FAIL(%d)" % len(fails))
R["fails"] = fails
R["counts"] = {"before_A": n0, "after_A": n1, "after_BCD": n2, "before_F": n3, "after_F": n4}
json.dump(R, open("/home/xkr/work/fix/acceptance_result.json", "w"), ensure_ascii=False, indent=1)
print("saved /home/xkr/work/fix/acceptance_result.json")