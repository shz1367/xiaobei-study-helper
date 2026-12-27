import ctypes
import json
import shutil
import sys
import time
from ctypes import wintypes
from pathlib import Path

import webview
import ai
import config
import db
import pptx_parser

BASE_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
WEB_DIR = BASE_DIR / "web"

def _set_clipboard(text):
    try:
        u = ctypes.windll.user32
        k = ctypes.windll.kernel32
        k.GlobalAlloc.restype = wintypes.HGLOBAL
        k.GlobalLock.restype = wintypes.LPVOID
        if not u.OpenClipboard(None):
            return False
        try:
            u.EmptyClipboard()
            data = str(text).encode("utf-16-le") + b"\x00\x00"
            h = k.GlobalAlloc(0x0002, len(data))
            if not h:
                return False
            p = k.GlobalLock(h)
            if not p:
                return False
            ctypes.memmove(p, data, len(data))
            k.GlobalUnlock(h)
            if not u.SetClipboardData(13, h):
                k.GlobalFree(h)
                return False
            return True
        finally:
            u.CloseClipboard()
    except Exception:
        return False

class Api:
    def __init__(self):
        self._window = None
        db.init_db()
        config.SAMPLES_DIR.mkdir(parents=True, exist_ok=True)

    def __getstate__(self):
        state = self.__dict__.copy()
        state.pop("_window", None)
        return state

    def set_window(self, w):
        self._window = w

    def get_config(self):
        return config.load_config()

    def save_config(self, cfg):
        return {"ok": True, "config": config.save_config(cfg or {}), "message": "设置已保存"}

    def _file_info(self, path):
        p = Path(str(path or ""))
        return p.name, p.exists()

    def _decor(self, r):
        it = dict(r)
        try:
            it["slides"] = json.loads(it.get("slides_json") or "[]")
        except Exception:
            it["slides"] = []
        it["file_name"], it["file_exists"] = self._file_info(it.get("file_path"))
        return it

    def _doc_view(self, r):
        it = dict(r)
        try:
            it["content"] = json.loads(it.get("content_json") or "{}")
        except Exception:
            it["content"] = {}
        ppt = db.get_ppt(it.get("ppt_id"))
        if ppt:
            ppt_name, exists = self._file_info(ppt.get("file_path"))
            title = ppt.get("title") or Path(ppt_name).stem or "未命名课件"
            it["ppt_title"] = title
            it["ppt_file_name"] = ppt_name
            it["ppt_missing"] = not exists
            it["ppt_label"] = title + (" · 原课件文件已删除" if not exists else "")
        else:
            it["ppt_title"] = "原课件已删除"
            it["ppt_file_name"] = ""
            it["ppt_missing"] = True
            it["ppt_label"] = "原课件已删除"
        return it

    def list_ppts(self):
        return {"ok": True, "items": [self._decor(r) for r in db.list_ppts()]}

    def get_ppt(self, pid):
        r = db.get_ppt(int(pid))
        if not r:
            return {"ok": False, "message": "这份课件不存在或已被删除"}
        return {"ok": True, "item": self._decor(r)}

    def import_ppt_dialog(self):
        if not self._window:
            return {"ok": False, "message": "窗口尚未准备好"}
        try:
            fd = getattr(webview, "FileDialog", None)
            dt = fd.OPEN if fd else getattr(webview, "OPEN_DIALOG", 10)
            res = self._window.create_file_dialog(
                dt,
                allow_multiple=False,
                file_types=("PPTX 课件 (*.pptx)", "所有文件 (*.*)")
            )
        except Exception as e:
            return {"ok": False, "message": f"打开文件选择框失败：{e}"}
        if not res:
            return {"ok": False, "cancelled": True}
        path = res[0] if isinstance(res, (list, tuple)) else res
        return self._import_file(path)

    def _import_file(self, path):
        src = Path(path)
        if src.suffix.lower() != ".pptx":
            return {"ok": False, "message": "请选择 .pptx 格式的课件文件，其他格式小北暂时读不了"}
        if not src.exists():
            return {"ok": False, "message": "选择的文件不存在，请重新选一次"}
        up = BASE_DIR / "uploads"
        up.mkdir(parents=True, exist_ok=True)
        dest = up / f"{int(time.time())}_{src.name}"
        try:
            shutil.copy2(src, dest)
        except Exception as e:
            return {"ok": False, "message": f"没能复制这份课件：{e}"}
        try:
            sc, status, slides = pptx_parser.parse_pptx(dest)
        except pptx_parser.PageLimitExceeded:
            try:
                dest.unlink(missing_ok=True)
            except Exception:
                pass
            return {"ok": False, "error_code": "page_limit", "message": pptx_parser.PAGE_LIMIT_MESSAGE}
        except Exception as e:
            try:
                dest.unlink(missing_ok=True)
            except Exception:
                pass
            return {"ok": False, "message": f"这份文件打不开或已损坏，小北没能解析，请换一份 .pptx 课件试试（{e}）"}
        pid = db.add_ppt(src.stem, dest, sc, status, slides)
        if status == "failed":
            return {"ok": True, "ppt_id": pid, "status": "failed", "message": "已导入，但没提取到文字：可能是图片版 PPT，小北暂时读不了，建议换文字版课件"}
        return {"ok": True, "ppt_id": pid, "status": "success", "message": f"导入好了，共 {sc} 页"}

    def load_sample_ppt(self):
        sp = config.SAMPLES_DIR / "小北示例课件.pptx"
        if not sp.exists():
            pptx_parser.create_sample_pptx(sp)
        for r in db.list_ppts():
            if Path(r["file_path"]).name == sp.name:
                return {"ok": True, "ppt_id": r["id"], "message": "示例课件已在列表中"}
        try:
            sc, status, slides = pptx_parser.parse_pptx(sp)
        except pptx_parser.PageLimitExceeded:
            return {"ok": False, "error_code": "page_limit", "message": pptx_parser.PAGE_LIMIT_MESSAGE}
        except Exception as e:
            return {"ok": False, "message": f"示例课件没能打开：{e}"}
        pid = db.add_ppt("小北示例课件", sp, sc, status, slides)
        return {"ok": True, "ppt_id": pid, "message": f"示例课件已载入，共 {sc} 页"}

    def delete_ppt(self, pid):
        db.delete_ppt(int(pid))
        return {"ok": True, "message": "课件及关联文档、疑惑已删除"}

    def generate_doc(self, pid):
        r = db.get_ppt(int(pid))
        if not r:
            return {"ok": False, "message": "请先选一份课件，小北才能整理文档"}
        res = ai.generate_study_doc(r, config.load_config())
        if not res.get("ok"):
            return res
        d = res["data"]
        did = db.add_document(r["id"], d.get("title") or (r["title"] + " - 学习文档"), d)
        return {"ok": True, "doc_id": did, "message": "学习文档生成好了"}

    def list_docs(self):
        return {"ok": True, "items": [self._doc_view(r) for r in db.list_documents()]}

    def get_doc(self, did):
        r = db.get_document(int(did))
        if not r:
            return {"ok": False, "message": "文档不存在或已被删除"}
        return {"ok": True, "item": self._doc_view(r)}

    def delete_doc(self, did):
        db.delete_document(int(did))
        return {"ok": True, "message": "学习文档已删除"}

    def copy_text(self, text):
        if _set_clipboard(text):
            return {"ok": True, "message": "已复制全文"}
        return {"ok": False, "message": "没能写入剪贴板，请稍后再试"}

    def ask_question(self, pid, scope, q):
        q = (q or "").strip()
        if not q:
            return {"ok": False, "message": "请输入你想问的问题"}
        r = db.get_ppt(int(pid))
        if not r:
            return {"ok": False, "message": "请先选一份课件，小北才能帮你提问"}
        return ai.answer_question(r, scope or "all", q, config.load_config())

    def save_doubt(self, pid, scope, q, a, sp):
        db.add_doubt(int(pid), str(scope or ""), str(q or ""), str(a or ""), str(sp or ""))
        return {"ok": True, "message": "已存进疑惑本"}

    def list_doubts(self, status=None):
        items = []
        for r in db.list_doubts(status if status else None):
            it = dict(r)
            ppt = db.get_ppt(it.get("ppt_id"))
            if ppt:
                _, exists = self._file_info(ppt.get("file_path"))
                it["ppt_missing"] = not exists
                if not it.get("ppt_title"):
                    it["ppt_title"] = ppt.get("title") or "未命名课件"
            else:
                it["ppt_title"] = "原课件已删除"
                it["ppt_missing"] = True
            items.append(it)
        return {"ok": True, "items": items}

    def toggle_doubt(self, did):
        ns = db.toggle_doubt(int(did))
        if not ns:
            return {"ok": False, "message": "这条疑惑不存在或已被删除"}
        label = "已解决" if ns == "resolved" else "未解决"
        return {"ok": True, "status": ns, "message": f"已标记为{label}"}

    def delete_doubt(self, did):
        db.delete_doubt(int(did))
        return {"ok": True, "message": "疑惑已删除"}

    def clear_all_data(self):
        with db.get_conn() as conn:
            conn.execute("DELETE FROM doubts")
            conn.execute("DELETE FROM documents")
            conn.execute("DELETE FROM ppts")
            conn.commit()
        return {"ok": True, "message": "已清空课件、学习文档和疑惑本，API 设置已保留"}