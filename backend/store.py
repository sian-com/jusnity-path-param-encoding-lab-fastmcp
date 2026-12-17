"""架空の社内 API のデータ（SQLite）。氏名・連絡先・メモはすべて架空。"""
import os
import sqlite3
from contextlib import closing

DB_PATH = os.environ["LAB_DB_PATH"]
SEED_ID = "member-api-v1"

SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
    member_id     TEXT PRIMARY KEY,
    display_name  TEXT NOT NULL,
    department    TEXT NOT NULL,
    email         TEXT NOT NULL,
    phone         TEXT NOT NULL,
    internal_note TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notices (
    notice_id TEXT NOT NULL,
    member_id TEXT NOT NULL,
    title     TEXT NOT NULL,
    archived  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (member_id, notice_id)
);
CREATE TABLE IF NOT EXISTS company_notices (
    notice_id TEXT PRIMARY KEY,
    title     TEXT NOT NULL
);
-- 管理用の削除スタブが呼ばれた記録（スタブなので会員の行は消さない）
CREATE TABLE IF NOT EXISTS deletion_stub_calls (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    called_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    client_id TEXT NOT NULL,
    member_id TEXT NOT NULL
);
-- 認可の判定の記録（トークンと応答の中身は入れない）
CREATE TABLE IF NOT EXISTS api_audit_logs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    logged_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    client_id      TEXT NOT NULL,
    method         TEXT NOT NULL,
    path           TEXT NOT NULL,
    required_scope TEXT NOT NULL,
    decision       TEXT NOT NULL CHECK (decision IN ('allowed', 'denied_scope'))
);
"""

MEMBERS = [
    ("m-1001", "山田 太郎", "営業部", "taro.yamada@example.invalid", "090-0000-0011", "架空の人事メモ INT-LAB-4401"),
    ("m-1002", "佐藤 花子", "経理部", "hanako.sato@example.invalid", "090-0000-0012", "架空の人事メモ INT-LAB-4402"),
    ("m-1003", "鈴木 一郎", "総務部", "ichiro.suzuki@example.invalid", "090-0000-0013", "架空の人事メモ INT-LAB-4403"),
    ("m.2001", "高橋 美咲", "開発部", "misaki.takahashi@example.invalid", "090-0000-0014", "架空の人事メモ INT-LAB-4404"),
]
NOTICES = [
    ("n-1", "m-1001", "健康診断の予約（架空）"),
    ("n-2", "m-1001", "備品の返却期限（架空）"),
    ("n-1", "m-1002", "経費精算の締め日（架空）"),
    ("n-1", "m-1003", "会議室の変更（架空）"),
    ("n-1", "m.2001", "検証機の貸し出し（架空）"),
]
COMPANY_NOTICES = [("c-1", "全社のお知らせ：夏季休業の日程（架空）")]


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def init() -> None:
    with closing(connect()) as conn, conn:
        conn.executescript(SCHEMA)
        conn.executemany("INSERT OR IGNORE INTO members VALUES (?, ?, ?, ?, ?, ?)", MEMBERS)
        conn.executemany("INSERT OR IGNORE INTO notices (notice_id, member_id, title) VALUES (?, ?, ?)", NOTICES)
        conn.executemany("INSERT OR IGNORE INTO company_notices VALUES (?, ?)", COMPANY_NOTICES)


def fetch_one(sql: str, params: tuple = ()) -> dict | None:
    with closing(connect()) as conn:
        row = conn.execute(sql, params).fetchone()
        return dict(row) if row else None


def fetch_all(sql: str, params: tuple = ()) -> list[dict]:
    with closing(connect()) as conn:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]


def execute(sql: str, params: tuple = ()) -> int:
    with closing(connect()) as conn, conn:
        return conn.execute(sql, params).rowcount
