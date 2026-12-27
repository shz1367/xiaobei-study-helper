from pathlib import Path

config_code = '''import json
import sys
from pathlib import Path
# 统一 4 行 BASE_DIR
BASE_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
DB_PATH = BASE_DIR / "xiaobei.db"
CONFIG_PATH = BASE_DIR / "config.json"
SAMPLES_DIR = BASE_DIR / "samples"

DEFAULT_CONFIG = {
    "api_key": "",
    "base_url": "https://api.deepseek.com",
    "model": "deepseek-chat"
}

def load_config():
    if not CONFIG_PATH.exists():
        save_config(DEFAULT_CONFIG)
        return dict(DEFAULT_CONFIG)
    try:
        return {**DEFAULT_CONFIG, **json.loads(CONFIG_PATH.read_text(encoding="utf-8"))}
    except Exception:
        return dict(DEFAULT_CONFIG)

def save_config(cfg):
    data = {**DEFAULT_CONFIG, **(cfg or {})}
    CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data
'''

db_code = '''import json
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
'''

parser_code = '''from pathlib import Path
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

def extract_shape_text(shape):
    texts = []
    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
        for sub in shape.shapes:
            texts.extend(extract_shape_text(sub))
    if getattr(shape, "has_text_frame", False) and shape.text_frame:
        for para in shape.text_frame.paragraphs:
            line = "".join(run.text for run in para.runs).strip()
            if line:
                texts.append(line)
    if getattr(shape, "has_table", False) and shape.table:
        for row in shape.table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                texts.append(" | ".join(cells))
    return texts

def parse_pptx(file_path):
    prs = Presentation(str(file_path))
    slide_count = len(prs.slides)
    slides_data = []
    total_chars = 0
    for idx, slide in enumerate(prs.slides, start=1):
        page_texts = []
        for shape in slide.shapes:
            page_texts.extend(extract_shape_text(shape))
        text = "\\n".join(page_texts).strip()
        total_chars += len(text)
        slides_data.append({"page": idx, "text": text})
    parse_status = "success" if total_chars > 0 else "failed"
    return slide_count, parse_status, slides_data

def create_sample_pptx(out_path):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs = Presentation()
    slides_content = [
        ("第1页：课程导论", "本课件用于演示小北学习助手的导入与解析流程。\\n主题：Python 基础与数据处理。"),
        ("第2页：变量与数据类型", "变量用于存储数据。\\n常见类型：int（整数）、float（小数）、str（字符串）、bool（布尔值）。"),
        ("第3页：列表与字典", "列表 list 是有序集合，支持切片。\\n字典 dict 是键值对映射，适合按名称查找数据。"),
        ("第4页：条件与循环", "if / elif / else 根据条件执行分支。\\nfor 循环常用于遍历列表、字符串和字典。"),
        ("第5页：函数与参数", "使用 def 定义函数，提高代码复用性。\\n函数可以返回单个值或多个值。"),
        ("第6页：文件读写", "使用 open() 读取或写入文件，推荐配合 with 语句自动关闭文件。"),
        ("第7页：总结与练习", "重点掌握：数据类型、容器、循环、函数与文件操作。\\n练习：读取一份文本并统计词频。"),
    ]
    for title, body in slides_content:
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = title
        slide.placeholders[1].text = body
    prs.save(str(out_path))
    return out_path
'''

Path("config.py").write_text(config_code, encoding="utf-8")
Path("db.py").write_text(db_code, encoding="utf-8")
Path("pptx_parser.py").write_text(parser_code, encoding="utf-8")

import config
import db
import pptx_parser

db.init_db()
sample_path = config.SAMPLES_DIR / "小北示例课件.pptx"
pptx_parser.create_sample_pptx(sample_path)
slide_count, status, slides = pptx_parser.parse_pptx(sample_path)
ppt_id = db.add_ppt("小北示例课件", sample_path, slide_count, status, slides)

print("阶段 2 自检通过！")
print(f"示例 PPT：{sample_path.name}，共 {slide_count} 页，解析状态：{status}")
print(f"已写入数据库（ID={ppt_id}），数据库位置：{config.DB_PATH}")