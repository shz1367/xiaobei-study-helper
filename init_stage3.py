from pathlib import Path

Path("web").mkdir(exist_ok=True)

Path(".gitignore").write_text("""__pycache__/
*.pyc
config.json
xiaobei.db
uploads/
build/
dist/
*.spec
test_api.py
""", encoding="utf-8")

Path("ai.py").write_text(r'''import json
import re
import requests

def _extract_json(text):
    if not text:
        return None
    s = re.sub(r"^```(?:json)?\s*", "", text.strip(), flags=re.I)
    s = re.sub(r"\s*```$", "", s)
    a, b = s.find("{"), s.rfind("}")
    if a == -1 or b == -1 or b <= a:
        return None
    try:
        return json.loads(s[a:b+1])
    except Exception:
        return None

def _call_api(messages, cfg, expect_json=True):
    key = (cfg.get("api_key") or "").strip()
    if not key:
        return {"ok": False, "error_code": "no_key", "message": "请先在设置中填写 DeepSeek API Key"}
    base = (cfg.get("base_url") or "https://api.deepseek.com").strip().rstrip("/")
    model = (cfg.get("model") or "deepseek-chat").strip()
    url = f"{base}/chat/completions"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    payload = {"model": model, "messages": messages, "stream": False, "temperature": 0.3}
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=60)
    except requests.exceptions.Timeout:
        return {"ok": False, "error_code": "network", "message": "网络请求超时，请检查网络后重试"}
    except requests.exceptions.ConnectionError:
        return {"ok": False, "error_code": "network", "message": "网络连接失败，请检查网络后重试"}
    except Exception as e:
        return {"ok": False, "error_code": "network", "message": f"网络请求异常：{e}"}

    if r.status_code == 401:
        return {"ok": False, "error_code": "auth", "message": "API Key 无效或已过期，请在设置中检查"}
    if r.status_code == 402:
        return {"ok": False, "error_code": "balance", "message": "DeepSeek 余额不足，请前往开放平台充值"}
    if r.status_code != 200:
        return {"ok": False, "error_code": "api", "message": f"接口返回异常（状态码 {r.status_code}）：{r.text[:200]}"}

    try:
        content = r.json()["choices"][0]["message"]["content"]
    except Exception:
        return {"ok": False, "error_code": "parse", "message": "AI 返回内容无法解析，请重试"}

    if not expect_json:
        return {"ok": True, "content": content}

    data = _extract_json(content)
    if not isinstance(data, dict):
        return {"ok": False, "error_code": "parse", "message": "AI 返回格式异常，请重试"}
    return {"ok": True, "data": data}

def generate_study_doc(ppt, cfg):
    try:
        slides = json.loads(ppt.get("slides_json") or "[]")
    except Exception:
        slides = []
    if not slides:
        return {"ok": False, "message": "该课件没有可用的文字内容，无法生成文档"}
    text = "\n\n".join(f"【第{s['page']}页】\n{s.get('text','')}" for s in slides)
    prompt = f"""你是“小北学习助手”，请把下面课件整理成中文学习文档。
严格只基于课件内容，不要编造课外知识。
只返回一个 JSON 对象，格式：
{{"title":"标题","summary":"概述","sections":[{{"heading":"章节","points":["要点"],"source_pages":[1]}}],"review_questions":["问题"]}}
课件内容：
{text}"""
    msgs = [{"role": "system", "content": "只输出合法 JSON。"}, {"role": "user", "content": prompt}]
    last = None
    for _ in range(2):
        res = _call_api(msgs, cfg, True)
        if not res.get("ok"):
            last = res.get("message", "生成失败")
            if res.get("error_code") in ("no_key", "auth", "balance", "network"):
                return res
            continue
        d = res["data"]
        if d.get("sections") and isinstance(d["sections"], list):
            d.setdefault("title", ppt.get("title") or "学习文档")
            d.setdefault("summary", "")
            d.setdefault("review_questions", [])
            return {"ok": True, "data": d}
        last = "AI 返回格式异常，请重试"
    return {"ok": False, "message": last or "生成失败"}

def _parse_pages(scope, slides):
    if not scope or scope == "all":
        return slides[:8], "整份课件（按规则仅读取前 8 页）"
    raw = str(scope).replace("，", ",").strip()
    pages = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            x, y = part.split("-", 1)
            if not x.isdigit() or not y.isdigit():
                return None, ""
            a, b = int(x), int(y)
            if a > b:
                a, b = b, a
            pages.update(range(a, b + 1))
        else:
            if not part.isdigit():
                return None, ""
            pages.add(int(part))
    if not pages:
        return None, ""
    total = len(slides)
    for p in pages:
        if p < 1 or p > total:
            return None, f"页码超出范围（该课件共 {total} 页）"
    selected = [s for s in slides if s.get("page") in pages]
    return selected, f"指定页：第 {', '.join(map(str, sorted(pages)))} 页"

def answer_question(ppt, scope, question, cfg):
    try:
        slides = json.loads(ppt.get("slides_json") or "[]")
    except Exception:
        slides = []
    if not slides:
        return {"ok": False, "message": "该课件没有可提取的文字内容，无法提问"}
    selected, desc = _parse_pages(scope, slides)
    if selected is None:
        return {"ok": False, "error_code": "invalid_page", "message": desc or "页码格式无效，请用如 2 或 1,3 或 2-4"}
    text = "\n\n".join(f"【第{s['page']}页】\n{s.get('text','')}" for s in selected)
    prompt = f"""你是“小北学习助手”。严格只根据下面课件内容回答。
如果未覆盖，covered=false，answer写“当前课件所选页面未覆盖该问题。”。
只返回 JSON：{{"covered":true,"answer":"回答","source_pages":[2]}}
范围：{desc}
问题：{question}
课件：
{text}"""
    msgs = [{"role": "system", "content": "只基于课件回答，只输出 JSON。"}, {"role": "user", "content": prompt}]
    last = None
    for _ in range(2):
        res = _call_api(msgs, cfg, True)
        if not res.get("ok"):
            last = res.get("message", "提问失败")
            if res.get("error_code") in ("no_key", "auth", "balance", "network"):
                return res
            continue
        d = res["data"]
        if "answer" in d:
            covered = bool(d.get("covered", True))
            ans = str(d.get("answer") or "").strip()
            pages = d.get("source_pages") or []
            if not isinstance(pages, list):
                pages = []
            pages = [int(p) for p in pages if str(p).isdigit()]
            if not covered:
                ans = ans or "当前课件所选页面未覆盖该问题。"
                pages = []
            return {"ok": True, "covered": covered, "answer": ans, "source_pages": pages, "scope_desc": desc}
        last = "AI 返回格式异常，请重试"
    return {"ok": False, "message": last or "提问失败"}
''', encoding="utf-8")

Path("api.py").write_text(r'''import ctypes, json, shutil, sys, time
from ctypes import wintypes
from pathlib import Path
import webview, ai, config, db, pptx_parser

BASE_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
WEB_DIR = BASE_DIR / "web"

def _set_clipboard(text):
    try:
        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        k.GlobalAlloc.restype = wintypes.HGLOBAL
        k.GlobalLock.restype = wintypes.LPVOID
        if not u.OpenClipboard(None): return False
        try:
            u.EmptyClipboard()
            data = str(text).encode("utf-16-le") + b"\x00\x00"
            h = k.GlobalAlloc(0x0002, len(data))
            if not h: return False
            p = k.GlobalLock(h)
            if not p: return False
            ctypes.memmove(p, data, len(data))
            k.GlobalUnlock(h)
            if not u.SetClipboardData(13, h):
                k.GlobalFree(h); return False
            return True
        finally:
            u.CloseClipboard()
    except Exception:
        return False

class Api:
    def __init__(self):
        self.window = None
        db.init_db()
        config.SAMPLES_DIR.mkdir(parents=True, exist_ok=True)

    def set_window(self, w): self.window = w

    def get_config(self): return config.load_config()
    def save_config(self, cfg):
        return {"ok": True, "config": config.save_config(cfg or {}), "message": "设置已保存"}

    def _decor(self, r):
        it = dict(r)
        try: it["slides"] = json.loads(it.get("slides_json") or "[]")
        except Exception: it["slides"] = []
        return it

    def list_ppts(self):
        return {"ok": True, "items": [self._decor(r) for r in db.list_ppts()]}

    def get_ppt(self, pid):
        r = db.get_ppt(int(pid))
        return {"ok": False, "message": "课件不存在或已被删除"} if not r else {"ok": True, "item": self._decor(r)}

    def import_ppt_dialog(self):
        if not self.window: return {"ok": False, "message": "窗口尚未准备好"}
        try:
            fd = getattr(webview, "FileDialog", None)
            dt = fd.OPEN if fd else getattr(webview, "OPEN_DIALOG", 10)
            res = self.window.create_file_dialog(dt, allow_multiple=False, file_types=("PPTX 课件 (*.pptx)", "所有文件 (*.*)"))
        except Exception as e:
            return {"ok": False, "message": f"打开文件选择框失败：{e}"}
        if not res: return {"ok": False, "cancelled": True}
        return self._import_file(res[0] if isinstance(res, (list, tuple)) else res)

    def _import_file(self, path):
        src = Path(path)
        if src.suffix.lower() != ".pptx": return {"ok": False, "message": "请选择 .pptx 格式的课件文件"}
        if not src.exists(): return {"ok": False, "message": "选择的文件不存在"}
        up = BASE_DIR / "uploads"
        up.mkdir(parents=True, exist_ok=True)
        dest = up / f"{int(time.time())}_{src.name}"
        try: shutil.copy2(src, dest)
        except Exception as e: return {"ok": False, "message": f"复制课件文件失败：{e}"}
        try: sc, status, slides = pptx_parser.parse_pptx(dest)
        except Exception as e: return {"ok": False, "message": f"文件解析失败：{e}"}
        pid = db.add_ppt(src.stem, dest, sc, status, slides)
        if status == "failed":
            return {"ok": True, "ppt_id": pid, "status": "failed", "message": "导入完成，但未提取到文字：可能为图片版PPT"}
        return {"ok": True, "ppt_id": pid, "status": "success", "message": f"PPT 导入成功（共 {sc} 页）"}

    def load_sample_ppt(self):
        sp = config.SAMPLES_DIR / "小北示例课件.pptx"
        if not sp.exists(): pptx_parser.create_sample_pptx(sp)
        for r in db.list_ppts():