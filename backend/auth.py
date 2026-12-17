"""呼び出し元サービスの認証（Bearer トークン）。"""
import hmac
import json
import os
import pathlib

from fastapi import HTTPException, Request

KNOWN_SCOPES = {"profile:read", "notices:read", "notices:write", "members:admin"}


def _load_clients() -> list[dict]:
    raw = json.loads((pathlib.Path(__file__).parent / "clients.json").read_text(encoding="utf-8"))
    clients = []
    for item in raw["clients"]:
        token = os.environ.get(item["token_env"], "")
        if len(token) < 16:
            raise RuntimeError(f"{item['token_env']} must be set (16 characters or more)")
        if not set(item["scopes"]) <= KNOWN_SCOPES:
            raise RuntimeError(f"unknown scope in clients.json for {item['client_id']}")
        clients.append({"client_id": item["client_id"], "token": token.encode("utf-8"), "scopes": sorted(item["scopes"])})
    if len({c["token"] for c in clients}) != len(clients):
        raise RuntimeError("each client must have its own token")
    return clients


CLIENTS = _load_clients()


def authenticate(request: Request) -> dict:
    """トークンから呼び出し元サービスを特定する。登録したスコープと要求の照合はしていない（層4の欠陥）。"""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    presented = token.strip().encode("utf-8")
    found = None
    for client in CLIENTS:
        if hmac.compare_digest(presented, client["token"]):
            found = client
    if scheme.lower() != "bearer" or found is None:
        raise HTTPException(401, "authentication_required", headers={"WWW-Authenticate": "Bearer"})
    return found
