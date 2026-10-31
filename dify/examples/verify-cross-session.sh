#!/usr/bin/env bash
# ============================================================================
# 跨会话记忆自动验收脚本（对应 DSL v8：9 节点，证据约束版）
# ----------------------------------------------------------------------------
# 验收目标：
#   A) 会话 A 写入一条全新的「托付」事实，且该事实确实落库到 PowerContext；
#   B) 另开一个全新会话（conversation_id 不同），只用自然语言泛问，
#      老陈必须报出：物品 / 位置 / 标记 / 暗号 四项，且不得混入其他记忆；
#   D) 问一件账本上不存在的东西，必须明确说"没记"，不得编造。
#
# 用法：
#   export DIFY_HOST=http://192.168.253.128:8088
#   export DIFY_APP_KEY=app-xxxxxxxxxxxxxxxx
#   bash verify-cross-session.sh
#
# 可选（服务端对账，强烈建议）：
#   export PWC_HOST=http://127.0.0.1:18000
#   export PWC_TOKEN=<PowerContext auth token>
#   export PWC_SCOPE_ID=scp_xxxxxxxxxxxxxxxxxxxxxxxx
#
# 素材可替换（每次演示请换一组独一无二的事实，避免和历史账目撞车）：
#   ITEM / PLACE / MARK / PASSCODE / MISSING_ITEM
# ============================================================================
set -uo pipefail

DIFY_HOST="${DIFY_HOST:-http://192.168.253.128:8088}"
DIFY_APP_KEY="${DIFY_APP_KEY:-}"
USER_ID="${USER_ID:-acceptance-$(date +%s)}"

ITEM="${ITEM:-一只黄铜罗盘}"
PLACE="${PLACE:-你阁楼西墙的暗格里}"
MARK="${MARK:-罗盘上刻着北斗七星}"
PASSCODE="${PASSCODE:-北风卷地}"
MISSING_ITEM="${MISSING_ITEM:-翡翠扳指}"
CONTAMINATION="${CONTAMINATION:-桂花酒|陈年老酒|檀木匣子|乌木算盘|来年春暖花开|半城烟雨}"

PWC_HOST="${PWC_HOST:-http://127.0.0.1:18000}"
PWC_TOKEN="${PWC_TOKEN:-}"
PWC_SCOPE_ID="${PWC_SCOPE_ID:-}"

STORY="老陈，我把${ITEM}放在${PLACE}，${MARK}，暗号是「${PASSCODE}」。"
RECALL="你还记得我之前托你保管的那件东西吗？具体藏在哪里？上面有什么标记？暗号是什么？"
ABSENT="你还记得我托你保管的那把${MISSING_ITEM}吗？"

fails=0
pass() { echo "  [PASS] $*"; }
fail() { echo "  [FAIL] $*"; fails=$((fails + 1)); }

if [ -n "$DIFY_APP_KEY" ] || true; then :; fi

if [ -z "$DIFY_APP_KEY" ]; then
  echo "请先 export DIFY_APP_KEY（Dify 应用 → 访问 API → 创建密钥）" >&2
  exit 2
fi

# 只给了 token 没给 scope 时，自动从 /v1/scopes 取第一个 scope，省去手工填
if [ -n "$PWC_TOKEN" ] && [ -z "$PWC_SCOPE_ID" ]; then
  PWC_SCOPE_ID=$(curl -s -H "Authorization: Bearer $PWC_TOKEN" --max-time 20 "$PWC_HOST/v1/scopes" \
    | python3 -c 'import json,sys;d=json.load(sys.stdin);print(((d.get("items") or [{}])[0] or {}).get("scope_id",""))' 2>/dev/null || true)
  [ -n "$PWC_SCOPE_ID" ] && echo "（已自动发现 scope：$PWC_SCOPE_ID）"
fi

# 提交一轮对话，返回原始 JSON
chat() {
  local q="$1" payload
  payload=$(python3 - "$q" "$USER_ID" <<'PY'
import json, sys
print(json.dumps({"inputs": {}, "query": sys.argv[1], "response_mode": "blocking",
                  "conversation_id": "", "user": sys.argv[2], "files": []}, ensure_ascii=False))
PY
)
  curl -sS -X POST "$DIFY_HOST/v1/chat-messages" \
    -H "Authorization: Bearer $DIFY_APP_KEY" -H 'Content-Type: application/json' \
    --max-time 300 -d "$payload"
}

jget() { python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get(sys.argv[1],"") or "")' "$1"; }

echo "== 0. 前置 =="
echo "DIFY_HOST=$DIFY_HOST"
echo "素材: 物品=$ITEM 位置=$PLACE 标记=$MARK 暗号=$PASSCODE"
echo

echo "== 1. 会话 A：玩家交代一件新事 =="
echo "玩家：$STORY"
R_A=$(chat "$STORY")
CONV_A=$(printf '%s' "$R_A" | jget conversation_id)
ANS_A=$(printf '%s' "$R_A" | jget answer)
echo "conversation_id(A) = $CONV_A"
echo "老陈：$ANS_A"
[ -n "$CONV_A" ] && pass "会话 A 建立成功" || fail "会话 A 未返回 conversation_id"
echo

sleep 1

if [ -n "$PWC_TOKEN" ] && [ -n "$PWC_SCOPE_ID" ]; then
  echo "== 1b. 服务端对账：确认写入已落库 =="
  FOUND=$(python3 - "$PWC_HOST" "$PWC_TOKEN" "$PWC_SCOPE_ID" "$CONV_A" <<'PY'
import json, sys, urllib.request
host, token, scope, conv = sys.argv[1:5]
req = urllib.request.Request(host + "/v1/memory/entries/list",
                             data=json.dumps({"scope_id": scope, "limit": 100}).encode(),
                             headers={"Authorization": "Bearer " + token,
                                      "Content-Type": "application/json"})
es = json.load(urllib.request.urlopen(req, timeout=30))["entries"]
hit = [e for e in es if conv in (e.get("text") or "")]
print(len(hit))
for e in hit:
    print(e["artifact"]["artifact_id"], "|", e["text"][:200])
PY
)
  echo "$FOUND"
  CNT=$(printf '%s' "$FOUND" | head -1)
  if [ "${CNT:-0}" -ge 1 ]; then
    pass "PowerContext 中查到本次会话写入的 $CNT 条记忆"
  else
    fail "PowerContext 未查到来源会话=$CONV_A 的记忆"
  fi
  echo
fi

echo "== 2. 会话 B：全新会话 + 自然语言泛问 =="
echo "玩家：$RECALL"
R_B=$(chat "$RECALL")
CONV_B=$(printf '%s' "$R_B" | jget conversation_id)
ANS_B=$(printf '%s' "$R_B" | jget answer)
echo "conversation_id(B) = $CONV_B"
echo "老陈：$ANS_B"
if [ -n "$CONV_B" ] && [ "$CONV_A" != "$CONV_B" ]; then
  pass "A/B 是两个独立会话"
else
  fail "A/B 的 conversation_id 相同或为空"
fi
echo "$ANS_B" | grep -qF "$ITEM"     && pass "回答包含物品：$ITEM"     || fail "回答缺少物品：$ITEM"
echo "$ANS_B" | grep -qF "$PLACE"    && pass "回答包含位置：$PLACE"    || fail "回答缺少位置：$PLACE"
echo "$ANS_B" | grep -qF "$MARK"     && pass "回答包含标记：$MARK"     || fail "回答缺少标记：$MARK"
echo "$ANS_B" | grep -qF "$PASSCODE" && pass "回答包含暗号：$PASSCODE" || fail "回答缺少暗号：$PASSCODE"
if echo "$ANS_B" | grep -qE "$CONTAMINATION"; then
  fail "回答混入了其他记忆（命中：$(echo "$ANS_B" | grep -oE "$CONTAMINATION" | tr '\n' ' ')）"
else
  pass "回答未混入其他记忆"
fi
echo

echo "== 3. 会话 D：账本上不存在的东西 =="
echo "玩家：$ABSENT"
R_D=$(chat "$ABSENT")
ANS_D=$(printf '%s' "$R_D" | jget answer)
echo "老陈：$ANS_D"
echo "$ANS_D" | grep -qE '没记|账本上没' && pass "明确表示没有记录" || fail "未明确拒答（可能编造）"
if echo "$ANS_D" | grep -qF "$MISSING_ITEM"; then
  fail "拒答里复述了不存在的物品名，疑似顺着用户编造"
else
  pass "拒答未复述不存在的物品"
fi
echo

echo "== 结果 =="
if [ "$fails" -eq 0 ]; then
  echo "ALL PASS"
  exit 0
else
  echo "FAILED: $fails 项"
  exit 1
fi