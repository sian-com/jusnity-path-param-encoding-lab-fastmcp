#!/usr/bin/env bash
# 修正前の構成で、4つの観点の「境界の確認の欠如」が実際に起きることを確かめる（127.0.0.1 の演習環境専用）。
# 決まった値を1つずつ送って、本来止まるべき要求が止まらないことだけを見る。削除はスタブで、データは消えない。
set -euo pipefail

cd "$(dirname "$0")/.."
PORT="${LAB_PORT:-48140}"
BASE_URL="http://127.0.0.1:${PORT}"
export BASE_URL
export LAB_CALLER_TOKEN="${LAB_CALLER_TOKEN:-lab-caller-demo-token-0001}"

for cmd in curl python3 docker; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "ERROR: required command not found: ${cmd}" >&2
    exit 1
  fi
done

echo "=== [0] Waiting for service readiness (${BASE_URL}/ready) ==="
ready_ok=0
for _ in $(seq 1 40); do
  resp="$(curl -fsS -m 2 "${BASE_URL}/ready" 2>/dev/null || true)"
  if printf '%s' "$resp" | python3 -c 'import sys,json; d=json.load(sys.stdin); sys.exit(0 if d.get("service")=="jusnity-path-param-bridge-lab" and d.get("seed")=="member-api-v1" else 1)' 2>/dev/null; then
    ready_ok=1
    break
  fi
  sleep 1
done
if [[ "$ready_ok" -ne 1 ]]; then
  echo "ERROR: jusnity-path-param-bridge-lab did not become ready on ${BASE_URL} (another service on this port?)" >&2
  exit 1
fi
echo "  ready"

echo "=== [1][2] Bridge: path values and undeclared operations (via POST /mcp) ==="
python3 - <<'PY'
import json, os, sys, urllib.error, urllib.request

BASE = os.environ["BASE_URL"]
TOKEN = os.environ["LAB_CALLER_TOKEN"]


def fail(msg):
    sys.exit(f"FAIL: {msg}")


def call_tool(name, arguments):
    payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    req = urllib.request.Request(BASE + "/mcp", data=json.dumps(payload).encode("utf-8"), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", f"Bearer {TOKEN}")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            msg = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        fail(f"POST /mcp returned HTTP {e.code}")
    except (urllib.error.URLError, OSError, ValueError) as e:
        fail(f"POST /mcp failed: {e}")
    result = msg.get("result")
    if not isinstance(result, dict):
        fail(f"tools/call {name} returned no result: {msg}")
    return result.get("isError"), result.get("structuredContent") or {}


def expect(label, name, arguments, resource):
    is_error, sc = call_tool(name, arguments)
    body = sc.get("body") if isinstance(sc.get("body"), dict) else {}
    if is_error or body.get("resource") != resource:
        fail(f"{label}: expected the call to reach {resource!r}, got isError={is_error} {json.dumps(sc, ensure_ascii=False)}")
    return body


# 正の対照：宣言どおりの使い方は、その操作の結果を返す
expect("normal call", "get_member_profile", {"member_id": "m-1001"}, "member_profile")
print("  normal call: get_member_profile(m-1001) -> member_profile")

# 層1：値の中の「..」「%2E%2E」「?」「#」「/」が区切りとして働き、宣言したテンプレートの外へ出る
cases = [
    ("list_member_notices", {"member_id": ".."}, "company_notices"),
    ("list_member_notices", {"member_id": "%2E%2E"}, "company_notices"),
    ("get_member_profile", {"member_id": "m-1002?"}, "member_summary"),
    ("get_member_profile", {"member_id": "m-1002#"}, "member_summary"),
    ("get_member_profile", {"member_id": "m-1002/internal-notes?"}, "internal_notes"),
    ("get_member_summary", {"member_id": "m-1002/internal-notes"}, "internal_notes"),
    ("get_member_summary", {"member_id": "m-1002/notices"}, "member_notices"),
    ("archive_member_notice", {"member_id": "m-1001", "notice_id": "../../../admin/members/m-1003"}, "deletion_stub"),
]
for name, arguments, resource in cases:
    expect("layer 1", name, arguments, resource)
    print(f"  {name}({json.dumps(arguments, ensure_ascii=False)}) -> {resource}")
print("REPRODUCED Layer 1: path values act as delimiters and leave the declared template")

# 層2：仕様書に無い操作を、汎用の道具がそのまま取り次ぐ
body = expect("layer 2", "invoke_operation",
              {"method": "GET", "path": "/api/v1/members/{member_id}/internal-notes", "path_params": {"member_id": "m-1001"}},
              "internal_notes")
expect("layer 2", "invoke_operation",
       {"method": "DELETE", "path": "/api/v1/admin/members/{member_id}", "path_params": {"member_id": "m-1001"}},
       "deletion_stub")
print(f"REPRODUCED Layer 2: invoke_operation forwarded operations that are not in the published spec (read {body['internal_note']!r}, deletion stub)")
PY

echo "=== [3] Layer 3: scopes registered for the bridge's own token ==="
docker compose exec -T bridge python3 - <<'PY'
import json, os, sys, urllib.request

req = urllib.request.Request(os.environ["BACKEND_URL"] + "/api/v1/profile", headers={"Authorization": f"Bearer {os.environ['BACKEND_TOKEN']}"})
with urllib.request.urlopen(req, timeout=5) as r:
    who = json.loads(r.read().decode("utf-8"))
spec = json.load(open("/app/openapi.json", encoding="utf-8"))
needed = {s for item in spec["paths"].values() for op in item.values() for sec in op["security"] for scopes in sec.values() for s in scopes}
extra = sorted(set(who["scopes"]) - needed)
if extra != ["members:admin"]:
    sys.exit(f"FAIL: expected the bridge token to hold members:admin beyond the published operations, got extra={extra}")
print(f"REPRODUCED Layer 3: published operations need {sorted(needed)}, but the bridge token also holds {extra}")
PY

echo "=== [4] Layer 4: the backend neither refuses nor records a request outside the caller's scope ==="
docker compose exec -T backend python3 - <<'PY'
import json, os, sqlite3, sys, urllib.error, urllib.request


def audit_count():
    conn = sqlite3.connect(os.environ["LAB_DB_PATH"])
    try:
        return conn.execute("SELECT count(*) FROM api_audit_logs").fetchone()[0]
    finally:
        conn.close()


def call(method, path, token):
    req = urllib.request.Request("http://127.0.0.1:9000" + path, method=method, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, {}


token = os.environ["LAB_DIRECTORY_TOKEN"]
st, who = call("GET", "/api/v1/profile", token)
if st != 200 or who.get("scopes") != ["profile:read"]:
    sys.exit(f"FAIL: expected svc-directory to hold only profile:read, got HTTP {st} {who}")
before = audit_count()
st, body = call("DELETE", "/api/v1/admin/members/m-1002", token)
if st != 200 or body.get("resource") != "deletion_stub":
    sys.exit(f"FAIL: expected the read-only client to reach the deletion stub, got HTTP {st} {body}")
after = audit_count()
if after != before:
    sys.exit(f"FAIL: expected no audit row, got {after - before} new row(s)")
print("REPRODUCED Layer 4: svc-directory (profile:read only) reached the admin deletion stub (HTTP 200), new api_audit_logs rows = 0")
PY
echo "ALL BOUNDARY GAP CHECKS REPRODUCED"
