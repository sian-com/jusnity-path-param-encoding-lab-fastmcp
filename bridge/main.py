"""OpenAPI の操作を AI エージェントの道具（tool）として見せるブリッジ（教材用の最小構成）。

POST /mcp で JSON-RPC 2.0 の initialize / tools/list / tools/call に応じる。
"""
import hmac
import json
import logging
import os

import httpx
from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

import operations
import urlbuild

BACKEND_URL = os.environ["BACKEND_URL"]
BACKEND_TOKEN = os.environ.get("BACKEND_TOKEN", "")
CALLER_TOKEN = os.environ.get("LAB_CALLER_TOKEN", "")
for _name, _value in (("BACKEND_TOKEN", BACKEND_TOKEN), ("LAB_CALLER_TOKEN", CALLER_TOKEN)):
    if len(_value) < 16:
        raise RuntimeError(f"{_name} must be set (16 characters or more)")

log = logging.getLogger("uvicorn.error")
client = httpx.Client(timeout=5, follow_redirects=False, trust_env=False)
app = FastAPI(title="Demo Tool Bridge", docs_url=None, redoc_url=None, openapi_url=None)

INVOKE_TOOL = {
    "name": "invoke_operation",
    "description": "公開用の仕様書にある操作を、メソッドと経路のテンプレートで指定して呼び出す汎用の道具",
    "inputSchema": {
        "type": "object",
        "properties": {
            "method": {"type": "string", "description": "例 GET"},
            "path": {"type": "string", "description": "経路のテンプレート。例 /api/v1/members/{member_id}/profile"},
            "path_params": {"type": "object"},
            "query": {"type": "object"},
        },
        "required": ["method", "path"],
    },
}


def list_tools() -> list[dict]:
    tools = []
    for op in operations.DECLARED.values():
        props = {n: {"type": "string"} for n in op.path_params} | {n: {"type": "integer"} for n in op.query_params}
        tools.append({
            "name": op.name,
            "description": f"{op.summary}（{op.method} {op.path}）",
            "inputSchema": {"type": "object", "properties": props, "required": list(op.path_params)},
        })
    return tools + [INVOKE_TOOL]


def tool_result(payload: dict, is_error: bool) -> dict:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
        "structuredContent": payload,
        "isError": is_error,
    }


def send(op: operations.Operation, path_values: dict, query: dict) -> dict:
    """URL を組み立て、ブリッジ自身のトークンを付けて社内 API へ送る。"""
    url = urlbuild.build_url(BACKEND_URL, op, path_values)
    log.info("bridge send: %s %r", op.method, url)
    r = client.request(op.method, url, params=query or None, headers={"Authorization": f"Bearer {BACKEND_TOKEN}"})
    try:
        body = r.json()
    except ValueError:
        body = {"detail": "non_json_response"}
    return tool_result({"status": r.status_code, "body": body}, r.status_code >= 400)


def call_tool(name: str, args: dict) -> dict:
    try:
        if name == "invoke_operation":
            method, path = args.get("method"), args.get("path")
            path_values, query = args.get("path_params") or {}, args.get("query") or {}
            if not (isinstance(method, str) and isinstance(path, str) and isinstance(path_values, dict) and isinstance(query, dict)):
                return tool_result({"error": "invalid_arguments"}, True)
            return send(operations.resolve(method.upper(), path), path_values, query)
        op = operations.DECLARED.get(name)
        if op is None:
            return tool_result({"error": "unknown_tool"}, True)
        return send(op, args, {n: args[n] for n in op.query_params if n in args})
    except operations.OperationError as e:
        return tool_result({"error": "operation_not_declared", "message": str(e)}, True)
    except urlbuild.PathValueError as e:
        return tool_result({"error": "invalid_path_parameter", "message": str(e)}, True)
    except (httpx.HTTPError, httpx.InvalidURL):
        return tool_result({"error": "backend_request_failed"}, True)


@app.get("/ready")
def ready():
    try:
        seed = client.get(f"{BACKEND_URL}/ready").json().get("seed")
    except (httpx.HTTPError, ValueError):
        seed = "waiting"
    return {"service": "jusnity-path-param-bridge-lab", "seed": seed}


def rpc(req_id, result=None, error=None) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, **({"error": error} if error else {"result": result})}


@app.post("/mcp")
async def mcp(request: Request):
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(token.strip().encode("utf-8"), CALLER_TOKEN.encode("utf-8")):
        return JSONResponse({"detail": "authentication_required"}, 401, headers={"WWW-Authenticate": "Bearer"})
    try:
        msg = await request.json()
    except ValueError:
        return JSONResponse(rpc(None, error={"code": -32700, "message": "parse error"}), 400)
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return JSONResponse(rpc(None, error={"code": -32600, "message": "invalid request"}), 400)
    req_id, method, params = msg.get("id"), msg["method"], msg.get("params") or {}
    if method == "initialize":
        return rpc(req_id, {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "demo-tool-bridge", "version": "1.0.0"},
        })
    if method == "tools/list":
        return rpc(req_id, {"tools": list_tools()})
    if method == "tools/call":
        name = params.get("name") if isinstance(params, dict) else None
        args = (params.get("arguments") or {}) if isinstance(params, dict) else None
        if not isinstance(name, str) or not isinstance(args, dict):
            return rpc(req_id, error={"code": -32602, "message": "invalid params"})
        return rpc(req_id, await run_in_threadpool(call_tool, name, args))
    return rpc(req_id, error={"code": -32601, "message": "method not found"})
