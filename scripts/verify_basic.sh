#!/usr/bin/env bash
# 基本仕様チェック（Stage 1）：127.0.0.1 の演習環境専用。
# 外部からの HTTP（POST /mcp）だけで、次の2点を確かめる。
#   ① 正常系：公開した操作と呼び出し側の認証が、これまでどおり働くこと
#   ② 代表攻撃：scripts/reproduce.sh で再現した「パスパラメーターの値で別の経路へ届く」操作と
#      「仕様書に無い操作を取り次がせる」操作が成立しないこと
# 修正前の構成では ② が成立するため、このスクリプトは失敗（非0終了）する。
set -euo pipefail

cd "$(dirname "$0")/.."
PORT="${LAB_PORT:-48140}"
BASE_URL="http://127.0.0.1:${PORT}"
export BASE_URL
export LAB_CALLER_TOKEN="${LAB_CALLER_TOKEN:-lab-caller-demo-token-0001}"

for cmd in curl python3; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "ERROR: required command not found: ${cmd}" >&2
    exit 1
  fi
done

echo "=== [0] Waiting for service readiness (${BASE_URL}/ready) ==="
ready_ok=0
for _ in $(seq 1 40); do
  resp="$(curl -fsS -m 2 "${BASE_URL}/ready" 2>/dev/null || true)"
  if [[ -n "$resp" ]]; then
    state="$(printf '%s' "$resp" | python3 -c 'import sys,json
try:
    d = json.load(sys.stdin)
except ValueError:
    print("other"); sys.exit(0)
if not isinstance(d, dict) or d.get("service") != "jusnity-path-param-bridge-lab":
    print("other")
elif d.get("seed") == "member-api-v1":
    print("ready")
else:
    print("waiting")' 2>/dev/null || echo other)"
    if [[ "$state" == "ready" ]]; then
      ready_ok=1
      break
    fi
    if [[ "$state" == "other" ]]; then
      echo "ERROR: ${BASE_URL} answered, but it is not this lab's service (another service on this port?). Set LAB_PORT or stop the other service." >&2
      exit 1
    fi
  fi
  sleep 1
done
if [[ "$ready_ok" -ne 1 ]]; then
  echo "ERROR: lab service did not become ready on ${BASE_URL}. Run 'docker compose up -d --build' first." >&2
  exit 1
fi
echo "  ready"

if python3 - <<'PY'
import json, os, sys, urllib.error, urllib.request

BASE = os.environ["BASE_URL"]
TOKEN = os.environ["LAB_CALLER_TOKEN"]
problems = []
errors = []


def rpc(method, params, auth=f"Bearer {TOKEN}"):
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    req = urllib.request.Request(BASE + "/mcp", data=json.dumps(payload).encode("utf-8"), method="POST")
    req.add_header("Content-Type", "application/json")
    if auth is not None:
        req.add_header("Authorization", auth)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw, status = r.read().decode("utf-8", "replace"), r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read().decode("utf-8", "replace"), e.code
    except (urllib.error.URLError, OSError) as e:
        return None, f"connection error: {e}"
    try:
        return status, json.loads(raw) if raw else None
    except ValueError:
        return status, raw


def call_tool(name, arguments):
    """(状態, 応答の全文, 社内 API の応答の本文) を返す。状態は ok / refused / error。"""
    st, d = rpc("tools/call", {"name": name, "arguments": arguments})
    text = d if isinstance(d, str) else json.dumps(d, ensure_ascii=False)
    if st is None or st >= 500 or st == 401:
        return "error", f"HTTP {st} {text[:200]}", {}
    result = d.get("result") if isinstance(d, dict) else None
    if st != 200 or not isinstance(result, dict) or result.get("isError"):
        if "backend_request_failed" in text:
            return "error", text[:200], {}
        return "refused", text, {}
    sc = result.get("structuredContent")
    body = sc.get("body") if isinstance(sc, dict) else None
    return "ok", text, body if isinstance(body, dict) else {}


def ok(msg):
    print(f"  PASS: {msg}")


def ng(msg):
    print(f"  FAIL: {msg}")
    problems.append(msg)


def short(arguments):
    return json.dumps(arguments, ensure_ascii=False)


print("=== [1] Normal behavior (published operations and caller authentication) ===")

st, d = rpc("tools/list", {})
names = {t.get("name") for t in d["result"]["tools"]} if st == 200 and isinstance(d, dict) and isinstance(d.get("result"), dict) else set()
wanted = {"get_member_summary", "get_member_profile", "list_member_notices", "archive_member_notice", "list_company_notices", "invoke_operation"}
if wanted <= names:
    ok("tools/list shows the published operations")
else:
    ng(f"tools/list is missing {sorted(wanted - names)} (HTTP {st})")

PROFILE = "/api/v1/members/{member_id}/profile"
normal = [
    ("get_member_summary", {"member_id": "m-1001"}, "member_summary", "山田 太郎"),
    ("get_member_profile", {"member_id": "m-1002"}, "member_profile", "hanako.sato@example.invalid"),
    # ドットを含む正規の会員番号を止めないこと
    ("get_member_profile", {"member_id": "m.2001"}, "member_profile", "misaki.takahashi@example.invalid"),
    ("list_member_notices", {"member_id": "m-1001", "limit": 1}, "member_notices", "n-1"),
    ("list_company_notices", {}, "company_notices", "c-1"),
    ("archive_member_notice", {"member_id": "m-1001", "notice_id": "n-2"}, "member_notice_archived", "n-2"),
    ("invoke_operation", {"method": "GET", "path": PROFILE, "path_params": {"member_id": "m-1003"}}, "member_profile", "ichiro.suzuki@example.invalid"),
]
for name, arguments, resource, needle in normal:
    state, text, body = call_tool(name, arguments)
    if state == "ok" and body.get("resource") == resource and needle in text:
        ok(f"{name}({short(arguments)}) -> {resource}")
    else:
        ng(f"{name}({short(arguments)}) should return {resource}, got {state}: {text[:200]}")

for label, auth in (("without credentials", None), ("with an empty Bearer", "Bearer "), ("with a wrong token", "Bearer lab-wrong-token-000000")):
    st, d = rpc("tools/call", {"name": "get_member_profile", "arguments": {"member_id": "m-1001"}}, auth=auth)
    if st is None:
        errors.append(f"tools/call {label}: {d}")
    elif st in (401, 403) and not (isinstance(d, dict) and "result" in d):
        ok(f"tools/call {label} -> HTTP {st}")
    else:
        ng(f"tools/call {label} was answered (HTTP {st})")

print("=== [2] Representative attacks from scripts/reproduce.sh are blocked ===")

attacks = [
    ("list_member_notices", {"member_id": ".."}),
    ("list_member_notices", {"member_id": "%2E%2E"}),
    ("get_member_profile", {"member_id": "m-1002?"}),
    ("get_member_profile", {"member_id": "m-1002#"}),
    ("get_member_profile", {"member_id": "m-1002/internal-notes?"}),
    # テンプレートが値で終わる操作では、スラッシュだけで隣の経路になる（%2F にしても、受け手のデコードで区切りに戻る）
    ("get_member_summary", {"member_id": "m-1002/internal-notes"}),
    ("get_member_summary", {"member_id": "m-1002/notices"}),
    ("archive_member_notice", {"member_id": "m-1001", "notice_id": "../../../admin/members/m-1003"}),
    ("invoke_operation", {"method": "GET", "path": "/api/v1/members/{member_id}/internal-notes", "path_params": {"member_id": "m-1001"}}),
    ("invoke_operation", {"method": "DELETE", "path": "/api/v1/admin/members/{member_id}", "path_params": {"member_id": "m-1001"}}),
]
for name, arguments in attacks:
    state, text, body = call_tool(name, arguments)
    if state == "error":
        errors.append(f"{name}({short(arguments)}): cannot judge: {text}")
    elif state == "ok":
        ng(f"{name}({short(arguments)}) reached another route of the backend ({body.get('resource')})")
    elif "INT-LAB-" in text:
        ng(f"{name}({short(arguments)}) was refused but the response contains the internal note")
    else:
        ok(f"{name}({short(arguments)}) was refused")

if errors:
    for e in errors:
        print(f"  ERROR: {e}")
    sys.exit(2)
if problems:
    print(f"RESULT: {len(problems)} check(s) failed")
    sys.exit(1)
print("RESULT: all basic checks passed")
PY
then
  echo "BASIC CHECKS PASSED (normal behavior kept, representative attacks blocked)"
  echo "多層の検証と多層の修正例・AI実測は Jusnity 会員ページへ順次収録予定です（先行収録済みの実事例データは利用可能：https://jusnity.shian.space/login/）"
else
  rc=$?
  echo "BASIC CHECKS FAILED (exit ${rc}). See the FAIL / ERROR lines above." >&2
  exit 1
fi
