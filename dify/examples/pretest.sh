#!/usr/bin/env bash
# One-command interactive pretest runner for the Dify x PowerContext entry.
# Run inside the VMware Ubuntu VM. The Dify app key is read silently and never
# written to disk or printed.
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DIFY_HOST="${DIFY_HOST:-http://127.0.0.1:8088}"
PWC_HOST="${PWC_HOST:-http://127.0.0.1:18000}"
PWC_ENV_FILE="${PWC_ENV_FILE:-$HOME/services/powercontext/powercontext.env}"
PWC_SCOPE_ID="${PWC_SCOPE_ID:-scp_11jkzk20vg44thgpwz16hywjrc}"

[ -f "$PWC_ENV_FILE" ] || {
  echo "FAIL: PowerContext env file not found: $PWC_ENV_FILE" >&2
  exit 1
}

PWC_TOKEN="$(sed -n 's/^POWERCONTEXT_SERVER_AUTH_TOKEN=//p' "$PWC_ENV_FILE")"
[ -n "$PWC_TOKEN" ] || {
  echo "FAIL: POWERCONTEXT_SERVER_AUTH_TOKEN missing from $PWC_ENV_FILE" >&2
  exit 1
}

printf "Dify app API key (input hidden): "
IFS= read -r -s DIFY_APP_KEY
printf '\n'
case "$DIFY_APP_KEY" in
  app-*) ;;
  *) echo "FAIL: expected an app-... API key" >&2; exit 1 ;;
esac

STAMP="$(date +%Y%m%d-%H%M%S)"
export DIFY_HOST PWC_HOST PWC_TOKEN PWC_SCOPE_ID DIFY_APP_KEY
export USER_ID="pretest-$STAMP"
export PRANK="老陈，${STAMP}我把你仓库门口那只铜铃刷成蓝漆了。"
export FOLLOWUP="老陈，${STAMP}你仓库门口那只铜铃还挂着吗？"
export EXPECT_KEYWORD="蓝漆"

echo "Dify host: $DIFY_HOST"
echo "PowerContext host: $PWC_HOST"
echo "PowerContext scope: $PWC_SCOPE_ID"
echo "Test case: $STAMP"
echo "The API key will not be displayed or saved."
bash "$SCRIPT_DIR/verify-cross-session.sh"
