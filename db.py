import json
import sqlite3
from datetime import datetime
from config import DB_PATH

def get_conn():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    with get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS ppts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            file_path TEXT NOT NULL,
            slide_count INTEGER DEFAULT 0,
            parse_status TEXT DEFAULT 'success',
            slides_json TEXT DEFAULT '[]',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ppt_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            content_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (ppt_id) REFERENCES ppts(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS doubts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ppt_id INTEGER NOT NULL,
            page_scope TEXT DEFAULT '',
            question TEXT NOT NULL,
            answer TEXT DEFAULT '',
            source_pages TEXT DEFAULT '',
            status TEXT DEFAULT 'unresolved',
            created_at TEXT NOT NULL,
            FOREIGN KEY (ppt_id) REFERENCES ppts(id) ON DELETE CASCADE
        );
        """)
        conn.commit()

def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def add_ppt(title, file_path, slide_count, parse_status, slides_data):
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO ppts (title, file_path, slide_count, parse_status, slides_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (title, str(file_path), slide_count, parse_status, json.dumps(slides_data, ensure_ascii=False), now_str())
        )
        conn.commit()
        return cur.lastrowid

def list_ppts():
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM ppts ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]

def get_ppt(ppt_id):
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM ppts WHERE id = ?", (ppt_id,)).fetchone()
        return dict(r) if r else None

def delete_ppt(ppt_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM ppts WHERE id = ?", (ppt_id,))
        conn.commit()

def add_document(ppt_id, title, content_obj):
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO documents (ppt_id, title, content_json, created_at) VALUES (?, ?, ?, ?)",
            (ppt_id, title, json.dumps(content_obj, ensure_ascii=False), now_str())
        )
        conn.commit()
        return cur.lastrowid

def list_documents():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT d.*, p.title AS ppt_title FROM documents d LEFT JOIN ppts p ON d.ppt_id = p.id ORDER BY d.id DESC"
        ).fetchall()
        return [dict(r) for r in rows]

def get_document(doc_id):
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        return dict(r) if r else None

def delete_document(doc_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        conn.commit()

def add_doubt(ppt_id, page_scope, question, answer, source_pages):
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO doubts (ppt_id, page_scope, question, answer, source_pages, status, created_at) VALUES (?, ?, ?, ?, ?, 'unresolved', ?)",
            (ppt_id, page_scope, question, answer, source_pages, now_str())
        )
        conn.commit()
        return cur.lastrowid

def list_doubts(status=None):
    with get_conn() as conn:
        if status:
            rows = conn.execute(
                "SELECT q.*, p.title AS ppt_title FROM doubts q LEFT JOIN ppts p ON q.ppt_id = p.id WHERE q.status = ? ORDER BY q.id DESC",
                (status,)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT q.*, p.title AS ppt_title FROM doubts q LEFT JOIN ppts p ON q.ppt_id = p.id ORDER BY q.id DESC"
            ).fetchall()
        return [dict(r) for r in rows]

def toggle_doubt(doubt_id):
    with get_conn() as conn:
        r = conn.execute("SELECT status FROM doubts WHERE id = ?", (doubt_id,)).fetchone()
        if not r:
            return None
        new_status = "resolved" if r["status"] == "unresolved" else "unresolved"
        conn.execute("UPDATE doubts SET status = ? WHERE id = ?", (new_status, doubt_id))
        conn.commit()
        return new_status

def delete_doubt(doubt_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM doubts WHERE id = ?", (doubt_id,))
        conn.commit()
