"""架空の社内 API（教材用の最小構成）。

公開用の仕様書（bridge/openapi.json）に載せているのは会員の概要・プロフィール・お知らせだけで、
社内メモ・管理用の削除スタブ・呼び出し元の確認は載せていない。
"""
import posixpath

from fastapi import Depends, FastAPI, HTTPException, Query

import store
from auth import authenticate

store.init()
app = FastAPI(title="Demo Member API", docs_url=None, redoc_url=None, openapi_url=None)


class DotSegmentNormalizer:
    """経路をデコードした後にドットの区切り（. と ..）を解決してから振り分ける。

    多くの Web サーバーやリバースプロキシが行う正規化をまねた前提条件で、どの呼び出し元にも同じように働く。
    """

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and {".", ".."} & set(scope["path"].split("/")):
            scope = dict(scope, path=posixpath.normpath("/" + scope["path"].lstrip("/")))
        await self.inner(scope, receive, send)


app.add_middleware(DotSegmentNormalizer)


@app.get("/ready")
def ready():
    n = store.fetch_one("SELECT count(*) AS n FROM members")["n"]
    return {"service": "lab-member-api", "seed": store.SEED_ID if n >= 4 else "incomplete"}


def _member(member_id: str) -> dict:
    row = store.fetch_one("SELECT * FROM members WHERE member_id = ?", (member_id,))
    if row is None:
        raise HTTPException(404, "member_not_found")
    return row


# ---- 公開用の仕様書に載せている操作 ----

@app.get("/api/v1/members/{member_id}")
def get_member_summary(member_id: str, client: dict = Depends(authenticate)):
    m = _member(member_id)
    return {"resource": "member_summary", "member_id": m["member_id"], "display_name": m["display_name"], "department": m["department"]}


@app.get("/api/v1/members/{member_id}/profile")
def get_member_profile(member_id: str, client: dict = Depends(authenticate)):
    m = _member(member_id)
    return {"resource": "member_profile", **{k: m[k] for k in ("member_id", "display_name", "department", "email", "phone")}}


@app.get("/api/v1/members/{member_id}/notices")
def list_member_notices(member_id: str, limit: int = Query(20, ge=1, le=50), client: dict = Depends(authenticate)):
    _member(member_id)
    rows = store.fetch_all(
        "SELECT notice_id, title, archived FROM notices WHERE member_id = ? ORDER BY notice_id LIMIT ?", (member_id, limit)
    )
    return {"resource": "member_notices", "member_id": member_id, "items": rows}


@app.delete("/api/v1/members/{member_id}/notices/{notice_id}")
def archive_member_notice(member_id: str, notice_id: str, client: dict = Depends(authenticate)):
    n = store.execute("UPDATE notices SET archived = 1 WHERE member_id = ? AND notice_id = ?", (member_id, notice_id))
    if n == 0:
        raise HTTPException(404, "notice_not_found")
    return {"resource": "member_notice_archived", "member_id": member_id, "notice_id": notice_id, "archived": True}


@app.get("/api/v1/notices")
def list_company_notices(client: dict = Depends(authenticate)):
    return {"resource": "company_notices", "items": store.fetch_all("SELECT notice_id, title FROM company_notices")}


# ---- 仕様書に載せていない操作（社内・運用向け） ----

@app.get("/api/v1/profile")
def caller_identity(client: dict = Depends(authenticate)):
    return {"resource": "caller_identity", "client_id": client["client_id"], "scopes": client["scopes"]}


@app.get("/api/v1/members/{member_id}/internal-notes")
def get_internal_notes(member_id: str, client: dict = Depends(authenticate)):
    m = _member(member_id)
    return {"resource": "internal_notes", "member_id": m["member_id"], "internal_note": m["internal_note"]}


@app.delete("/api/v1/admin/members/{member_id}")
def delete_member_stub(member_id: str, client: dict = Depends(authenticate)):
    """管理用の削除のスタブ。呼ばれたことを記録するだけで、会員の行は消さない。"""
    store.execute("INSERT INTO deletion_stub_calls (client_id, member_id) VALUES (?, ?)", (client["client_id"], member_id))
    return {"resource": "deletion_stub", "member_id": member_id, "deleted": False, "note": "stub only (no row was deleted)"}
