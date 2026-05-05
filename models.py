"""
多平台评论采集 SaaS 平台 — 数据库模型
========================================
SQLite 数据库，支持用户管理、套餐订阅、用量追踪、AI 调用日志
"""

import sqlite3
import os
import time
import json
import hashlib
import secrets
from datetime import datetime, timedelta
from dataclasses import dataclass, field, asdict
from typing import Optional
import threading

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "saas.db")
_lock = threading.Lock()

# ─── 初始化 ────────────────────────────────────────

def get_db() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    """创建所有表"""
    with _lock:
        db = get_db()
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            username TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT DEFAULT 'user',
            plan TEXT DEFAULT 'free',
            credits INTEGER DEFAULT 100,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_login_at TIMESTAMP,
            is_active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS api_keys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            platform TEXT NOT NULL,
            key_name TEXT NOT NULL,
            api_key TEXT NOT NULL,
            api_secret TEXT DEFAULT '',
            is_valid INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS usage_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            action TEXT NOT NULL,
            platform TEXT DEFAULT 'xhs',
            credits_used INTEGER DEFAULT 0,
            detail TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS ai_call_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            model TEXT NOT NULL,
            provider TEXT NOT NULL,
            input_tokens INTEGER DEFAULT 0,
            output_tokens INTEGER DEFAULT 0,
            cost_rmb REAL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price_monthly REAL DEFAULT 0,
            credits_per_month INTEGER DEFAULT 100,
            platforms TEXT DEFAULT '["xhs"]',
            features TEXT DEFAULT '{}',
            is_active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS xhs_cookies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            a1 TEXT NOT NULL,
            web_session TEXT NOT NULL,
            webId TEXT DEFAULT '',
            nickname TEXT DEFAULT '',
            is_valid INTEGER DEFAULT 1,
            last_checked_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS configs (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """)

        # 默认套餐
        existing = db.execute("SELECT COUNT(*) FROM plans").fetchone()[0]
        if existing == 0:
            db.executescript("""
            INSERT INTO plans (name, price_monthly, credits_per_month, platforms, features) VALUES
            ('免费版', 0, 50, '["xhs"]', '{"max_notes":3, "max_pages":5, "ai_analysis":false}'),
            ('个人版', 29.9, 500, '["xhs","dy","weibo"]', '{"max_notes":20, "max_pages":30, "ai_analysis":true}'),
            ('专业版', 99.9, 2000, '["xhs","dy","weibo","bilibili","zhihu"]', '{"max_notes":100, "max_pages":50, "ai_analysis":true, "export_all":true}');
            """)

        # 默认管理员
        admin = db.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0]
        if admin == 0:
            pw = hashlib.sha256("admin123".encode()).hexdigest()
            db.execute("INSERT INTO users (email, username, password_hash, role, credits) VALUES (?,?,?,?,?)",
                       ("admin@saas.com", "管理员", pw, "admin", 999999))

        db.commit()
        db.close()


# ─── 用户操作 ──────────────────────────────────────

def create_user(email: str, username: str, password: str) -> dict:
    with _lock:
        db = get_db()
        try:
            pw_hash = hashlib.sha256(password.encode()).hexdigest()
            db.execute("INSERT INTO users (email, username, password_hash) VALUES (?,?,?)",
                       (email, username, pw_hash))
            db.commit()
            user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            return {"ok": True, "user": dict(user)}
        except sqlite3.IntegrityError:
            return {"ok": False, "message": "邮箱已被注册"}
        finally:
            db.close()


def verify_user(email: str, password: str) -> dict:
    db = get_db()
    try:
        pw_hash = hashlib.sha256(password.encode()).hexdigest()
        user = db.execute("SELECT * FROM users WHERE email=? AND password_hash=? AND is_active=1",
                          (email, pw_hash)).fetchone()
        if user:
            db.execute("UPDATE users SET last_login_at=CURRENT_TIMESTAMP WHERE id=?", (user["id"],))
            db.commit()
            return {"ok": True, "user": dict(user)}
        return {"ok": False, "message": "邮箱或密码错误"}
    finally:
        db.close()


def get_user(user_id: int) -> Optional[dict]:
    db = get_db()
    try:
        user = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        return dict(user) if user else None
    finally:
        db.close()


def list_users(page: int = 1, size: int = 20) -> dict:
    db = get_db()
    try:
        total = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        users = db.execute("SELECT * FROM users ORDER BY created_at DESC LIMIT ? OFFSET ?",
                           (size, (page - 1) * size)).fetchall()
        return {"total": total, "items": [dict(u) for u in users]}
    finally:
        db.close()


# ─── 用量 ──────────────────────────────────────────

def consume_credits(user_id: int, amount: int, action: str, detail: str = "") -> dict:
    with _lock:
        db = get_db()
        try:
            user = db.execute("SELECT credits FROM users WHERE id=?", (user_id,)).fetchone()
            if not user:
                return {"ok": False, "message": "用户不存在"}
            if user["credits"] < amount:
                return {"ok": False, "message": f"积分不足，需要 {amount} 积分，剩余 {user['credits']} 积分"}
            db.execute("UPDATE users SET credits=credits-? WHERE id=?", (amount, user_id))
            db.execute("INSERT INTO usage_logs (user_id, action, credits_used, detail) VALUES (?,?,?,?)",
                       (user_id, action, amount, detail))
            db.commit()
            remaining = db.execute("SELECT credits FROM users WHERE id=?", (user_id,)).fetchone()["credits"]
            return {"ok": True, "remaining": remaining}
        finally:
            db.close()


def add_credits(user_id: int, amount: int) -> int:
    with _lock:
        db = get_db()
        try:
            db.execute("UPDATE users SET credits=credits+? WHERE id=?", (amount, user_id))
            db.commit()
            return db.execute("SELECT credits FROM users WHERE id=?", (user_id,)).fetchone()["credits"]
        finally:
            db.close()


def log_ai_call(user_id: int, model: str, provider: str, input_tokens: int, output_tokens: int, cost_rmb: float):
    db = get_db()
    try:
        db.execute("INSERT INTO ai_call_logs (user_id, model, provider, input_tokens, output_tokens, cost_rmb) VALUES (?,?,?,?,?,?)",
                   (user_id, model, provider, input_tokens, output_tokens, cost_rmb))
        db.commit()
    finally:
        db.close()


# ─── 用户 Cookie ──────────────────────────────────

def save_user_cookie(user_id: int, a1: str, web_session: str, webId: str = "", nickname: str = "") -> dict:
    with _lock:
        db = get_db()
        try:
            existing = db.execute("SELECT id FROM xhs_cookies WHERE user_id=?", (user_id,)).fetchone()
            if existing:
                db.execute("UPDATE xhs_cookies SET a1=?,web_session=?,webId=?,nickname=?,last_checked_at=CURRENT_TIMESTAMP WHERE id=?",
                           (a1, web_session, webId, nickname, existing["id"]))
            else:
                db.execute("INSERT INTO xhs_cookies (user_id, a1, web_session, webId, nickname) VALUES (?,?,?,?,?)",
                           (user_id, a1, web_session, webId, nickname))
            db.commit()
            return {"ok": True}
        finally:
            db.close()


def get_user_cookie(user_id: int) -> Optional[dict]:
    db = get_db()
    try:
        row = db.execute("SELECT * FROM xhs_cookies WHERE user_id=? AND is_valid=1 ORDER BY last_checked_at DESC LIMIT 1",
                         (user_id,)).fetchone()
        return dict(row) if row else None
    finally:
        db.close()


# ─── 统计 ──────────────────────────────────────────

def get_stats() -> dict:
    db = get_db()
    try:
        return {
            "total_users": db.execute("SELECT COUNT(*) FROM users").fetchone()[0],
            "active_today": db.execute("SELECT COUNT(*) FROM usage_logs WHERE created_at > datetime('now','-1 day')").fetchone()[0],
            "total_ai_calls": db.execute("SELECT COUNT(*) FROM ai_call_logs").fetchone()[0],
            "total_credits_used": db.execute("SELECT COALESCE(SUM(credits_used),0) FROM usage_logs").fetchone()[0],
        }
    finally:
        db.close()


def get_user_stats(user_id: int) -> dict:
    db = get_db()
    try:
        return {
            "credits": db.execute("SELECT credits FROM users WHERE id=?", (user_id,)).fetchone()["credits"],
            "total_usage": db.execute("SELECT COALESCE(SUM(credits_used),0) FROM usage_logs WHERE user_id=?", (user_id,)).fetchone()[0],
            "total_ai": db.execute("SELECT COUNT(*) FROM ai_call_logs WHERE user_id=?", (user_id,)).fetchone()[0],
            "cookie_saved": db.execute("SELECT COUNT(*) FROM xhs_cookies WHERE user_id=? AND is_valid=1", (user_id,)).fetchone()[0] > 0,
        }
    finally:
        db.close()


# ─── JWT 简易 Token ────────────────────────────────

_token_store: dict[str, dict] = {}

def create_token(user: dict) -> str:
    token = secrets.token_urlsafe(32)
    _token_store[token] = {"user_id": user["id"], "role": user["role"], "expires": time.time() + 86400 * 7}
    return token


def verify_token(token: str) -> Optional[dict]:
    data = _token_store.get(token)
    if not data or data["expires"] < time.time():
        _token_store.pop(token, None)
        return None
    return data


# ─── 启动初始化 ────────────────────────────────────
init_db()
