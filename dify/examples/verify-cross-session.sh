#!/usr/bin/env bash
# Cross-session memory acceptance (fail closed).
# Required: DIFY_APP_KEY, PWC_TOKEN, PWC_SCOPE_ID.
# Run inside the Ubuntu VM: PowerContext port 18000 is bound to VM loopback.

set -Eeuo pipefail

DIFY_HOST="$(printenv DIFY_HOST 2>/dev/null || true)"
DIFY_APP_KEY="$(printenv DIFY_APP_KEY 2>/dev/null || true)"
USER_ID="$(printenv USER_ID 2>/dev/null || true)"
PRANK="$(printenv PRANK 2>/dev/null || true)"
FOLLOWUP="$(printenv FOLLOWUP 2>/dev/null || true)"
EXPECT_KEYWORD="$(printenv EXPECT_KEYWORD 2>/dev/null || true)"
PWC_HOST="$(printenv PWC_HOST 2>/dev/null || true)"
PWC_TOKEN="$(printenv PWC_TOKEN 2>/dev/null || true)"
PWC_SCOPE_ID="$(printenv PWC_SCOPE_ID 2>/dev/null || true)"

[ -n "$DIFY_HOST" ] || DIFY_HOST="http://127.0.0.1:8088"
[ -n "$USER_ID" ] || USER_ID="player-001"
[ -n "$PRANK" ] || PRANK="老陈，你后院那口米缸，我舀了两升米喂鸡。"
[ -n "$FOLLOWUP" ] || FOLLOWUP="老陈，你后院那口米缸还满着吗？"
[ -n "$EXPECT_KEYWORD" ] || EXPECT_KEYWORD="喂鸡"
[ -n "$PWC_HOST" ] || PWC_HOST="http://127.0.0.1:18000"

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

[ -n "$DIFY_APP_KEY" ] || fail "DIFY_APP_KEY is required"
[ -n "$PWC_TOKEN" ] || fail "PWC_TOKEN is required; PowerContext readback cannot be skipped"
[ -n "$PWC_SCOPE_ID" ] || fail "PWC_SCOPE_ID is required; PowerContext readback cannot be skipped"
[ -n "$PRANK" ] && [ -n "$FOLLOWUP" ] && [ -n "$EXPECT_KEYWORD" ] || fail "PRANK, FOLLOWUP and EXPECT_KEYWORD must be non-empty"
printf '%s' "$PRANK" | grep -Fq -- "$EXPECT_KEYWORD" || fail "EXPECT_KEYWORD must occur in PRANK"
if printf '%s' "$FOLLOWUP" | grep -Fq -- "$EXPECT_KEYWORD"; then
  fail "EXPECT_KEYWORD must not occur in FOLLOWUP"
fi
[ "$PRANK" != "$FOLLOWUP" ] || fail "PRANK and FOLLOWUP must be different"

command -v curl >/dev/null 2>&1 || fail "curl is required"
command -v python3 >/dev/null 2>&1 || fail "python3 is required"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

json_get() {
  python3 - "$1" "$2" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as stream:
    payload = json.load(stream)
if not isinstance(payload, dict):
    raise SystemExit("response must be a JSON object")
value = payload.get(sys.argv[2])
if not isinstance(value, str) or not value:
    raise SystemExit("missing non-empty string field: " + sys.argv[2])
print(value)
PY
}

ask() {
  local query="$1"
  local output="$2"
  local payload status

  payload="$(python3 - "$query" "$USER_ID" <<'PY'
import json
import sys

print(json.dumps({
    "inputs": {},
    "query": sys.argv[1],
    "response_mode": "blocking",
    "conversation_id": "",
    "user": sys.argv[2],
    "files": [],
}, ensure_ascii=False))
PY
)" || fail "could not encode Dify request"

  status="$(curl -sS --connect-timeout 10 --max-time 300 \
    -X POST "$DIFY_HOST/v1/chat-messages" \
    -H "Authorization: Bearer $DIFY_APP_KEY" \
    -H "Content-Type: application/json" \
    -o "$output" -w '%{http_code}' \
    -d "$payload")" || fail "Dify request failed"
  [ "$status" = "200" ] || fail "Dify returned HTTP $status: $(head -c 500 "$output")"
}

echo "== Session A: create a new conversation =="
echo "Player: $PRANK"
ask "$PRANK" "$TMP/a.json"
A_CONV="$(json_get "$TMP/a.json" conversation_id)" || fail "session A missing conversation_id"
A_ANSWER="$(json_get "$TMP/a.json" answer)" || fail "session A missing answer"
echo "NPC: $A_ANSWER"
echo "conversation_id: $A_CONV"
echo

echo "== Session B: create a different new conversation =="
echo "Player: $FOLLOWUP"
ask "$FOLLOWUP" "$TMP/b.json"
B_CONV="$(json_get "$TMP/b.json" conversation_id)" || fail "session B missing conversation_id"
B_ANSWER="$(json_get "$TMP/b.json" answer)" || fail "session B missing answer"
echo "NPC: $B_ANSWER"
echo "conversation_id: $B_CONV"
echo

[ "$A_CONV" != "$B_CONV" ] || fail "session A and B reused the same conversation_id"
echo "PASS: two distinct conversation_id values"

if ! printf '%s' "$B_ANSWER" | grep -Fq -- "$EXPECT_KEYWORD"; then
  fail "session B answer did not contain the A-only keyword: $EXPECT_KEYWORD"
fi
echo "PASS: session B answer contains the A-only keyword: $EXPECT_KEYWORD"
echo

echo "== PowerContext persisted-memory readback =="
PWC_PAYLOAD="$(python3 - "$PWC_SCOPE_ID" <<'PY'
import json
import sys
print(json.dumps({"scope_id": sys.argv[1], "limit": 50}, ensure_ascii=False))
PY
)" || fail "could not encode PowerContext request"

PWC_STATUS="$(curl -sS --connect-timeout 10 --max-time 30 \
  -X POST "$PWC_HOST/v1/memory/entries/list" \
  -H "Authorization: Bearer $PWC_TOKEN" \
  -H "Content-Type: application/json" \
  -o "$TMP/memory.json" -w '%{http_code}' \
  -d "$PWC_PAYLOAD")" || fail "PowerContext request failed"
[ "$PWC_STATUS" = "200" ] || fail "PowerContext returned HTTP $PWC_STATUS: $(head -c 500 "$TMP/memory.json")"

python3 - "$TMP/memory.json" "$PRANK" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as stream:
    payload = json.load(stream)
if not isinstance(payload, dict):
    raise SystemExit("PowerContext response must be a JSON object")
entries = payload.get("entries")
if not isinstance(entries, list):
    raise SystemExit("PowerContext response is missing the entries array")

prank = sys.argv[2]
matches = [
    entry for entry in entries
    if isinstance(entry, dict) and prank in str(entry.get("text") or "")
]
print("entries in returned page:", len(entries))
if not matches:
    print("FAIL: the exact A-session input was not found in persisted memory")
    raise SystemExit(1)

for entry in matches[:3]:
    artifact = entry.get("artifact") or {}
    print("PASS: persisted text:", entry.get("text"))
    print("artifact_id:", artifact.get("artifact_id", "n/a"))
PY

echo
echo "PASS: complete acceptance (independent sessions + memory reuse + persisted PowerContext record)"
