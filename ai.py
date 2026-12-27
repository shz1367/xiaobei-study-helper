import json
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
        return json.loads(s[a:b + 1])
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
    text = "\n\n".join(f"【第{s['page']}页】\n{s.get('text', '')}" for s in slides)
    prompt = f"""你是“小北学习助手”，请把下面课件整理成中文学习文档。
严格只基于课件内容，不要编造课外知识。
只返回一个 JSON 对象，格式：
{{"title":"标题","summary":"概述","sections":[{{"heading":"章节","points":["要点"],"source_pages":[1]}}],"review_questions":["问题"]}}
课件内容：
{text}"""
    msgs = [
        {"role": "system", "content": "只输出合法 JSON。"},
        {"role": "user", "content": prompt}
    ]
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

# ===== 整份课件提问：本地关键词检索（覆盖 1~300 页） =====
MAX_PAGES = 300
MAX_CONTEXT_CHARS = 12000     # 单次送入模型的课件正文总字数上限
MAX_PAGE_CHARS = 1600         # 单页正文截断上限，避免个别超长页独占预算
MAX_SELECTED_PAGES = 30       # 单次最多送入模型的页数（宽泛问题/命中页多时）
SUPPLEMENT_LIMIT = 12         # 窄问题相关页少时，最多补充到 12 页，避免稀释重点
MIN_SELECTED_PAGES = 5        # 相关页不足时的补充目标页数
MIN_SELECTED_CHARS = 1800     # 相关页不足时的补充目标字数

_CN_SPLIT_WORDS = [
    "是什么", "为什么", "怎么样", "有哪些", "哪一个", "哪几个", "分别", "之间",
    "告诉我", "帮我", "请问", "一下", "什么", "怎么", "如何", "哪些", "哪个", "是否",
    "有没有", "是不是", "可以", "能否", "需要", "想要", "知道", "介绍", "说明", "讲讲",
    "关于", "有关", "以及", "并且", "但是", "因为", "所以", "如果", "就是", "还是",
    "或者", "我们", "你们", "他们", "这个", "那个", "这些", "那些", "总结", "概括",
    "梳理", "大纲", "目录", "整体", "整份", "全部", "所有", "主要", "具体", "内容",
    "部分", "课件", "重点", "复习", "概览", "综述", "框架", "多少", "的", "了", "和",
    "与", "及", "或", "在", "是", "有", "为", "对", "中", "上", "下", "里", "这",
    "那", "个", "些", "请", "问", "吗", "呢", "吧", "啊", "第", "页"
]
_CN_SPLIT_RE = re.compile("|".join(re.escape(w) for w in sorted(_CN_SPLIT_WORDS, key=len, reverse=True)))
_EN_STOP_WORDS = {
    "a", "an", "the", "of", "to", "in", "on", "at", "for", "and", "or", "is", "are",
    "was", "were", "be", "been", "do", "does", "did", "what", "which", "who", "whom",
    "how", "why", "when", "where", "can", "could", "would", "should", "about", "with",
    "from", "by", "it", "its", "this", "that", "these", "those", "please", "tell", "me",
    "summarize", "summary", "overview", "main", "all", "whole", "ppt", "slide", "slides",
    "page", "pages", "mean", "meaning"
}
_BROAD_RE = re.compile(
    r"总结|概括|梳理|大纲|目录|整体|整份|全部内容|主要内容|讲了什么|讲什么|概览|综述|框架|重点|复习|overview|summary|summarize",
    re.I
)

def _extract_keywords(question):
    """从问题中提取中文词/字组、英文词、数字与显式页码引用。"""
    q = (question or "").lower()
    page_refs = []
    for m in re.finditer(r"第\s*(\d{1,3})\s*页", q):
        n = int(m.group(1))
        if 1 <= n <= MAX_PAGES and n not in page_refs:
            page_refs.append(n)
    terms = {}
    def add(term, weight):
        term = term.strip()
        if term:
            terms[term] = max(terms.get(term, 0.0), weight)
    for m in re.finditer(r"[a-z][a-z0-9_+#.-]*|\d+(?:\.\d+)?", q):
        t = m.group().strip(".-_+#")
        if t and t not in _EN_STOP_WORDS:
            add(t, 2.0 if len(t) >= 2 else 1.0)
    for chunk in re.findall(r"[\u4e00-\u9fff]+", q):
        for part in _CN_SPLIT_RE.split(chunk):
            part = part.strip()
            if len(part) < 2:
                continue
            if len(part) <= 8:
                add(part, 2.5)
            if len(part) >= 4:
                for n in (2, 3):
                    for i in range(len(part) - n + 1):
                        add(part[i:i + n], 1.0 if n == 2 else 1.4)
    return page_refs, sorted(terms.items(), key=lambda x: -x[1])

def _page_text(slide):
    text = str(slide.get("text") or "").strip()
    if len(text) > MAX_PAGE_CHARS:
        text = text[:MAX_PAGE_CHARS] + "…（本页内容过长，已截断）"
    return text

def _score_pages(slides, keywords, page_refs):
    scores = {}
    for s in slides:
        p = int(s.get("page") or 0)
        text = _page_text(s).lower()
        if not text:
            scores[p] = 0.0
            continue
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        head = " ".join(lines[:2]).lower()
        score = 0.0
        for term, weight in keywords:
            c = text.count(term)
            if not c:
                continue
            score += weight * min(c, 3)
            if term in head:
                score += weight * 1.5
        if p in page_refs:
            score += 25.0
        scores[p] = round(score, 2)
    return scores

def _outline_pages(slides, max_headings=5):
    """标题/大纲/首尾代表页，适合宽泛问题；标题页在全册均匀取样，避免集中在前段。"""
    heads = []
    for s in slides:
        lines = [ln.strip() for ln in str(s.get("text") or "").splitlines() if ln.strip()]
        if lines and len(lines[0]) <= 28 and not lines[0].endswith(("。", ".", "！", "?", "？", "；", ";")):
            heads.append(int(s["page"]))
    if len(heads) > max_headings:
        step = len(heads) / float(max_headings)
        heads = [heads[min(len(heads) - 1, int(i * step))] for i in range(max_headings)]
    return [int(s["page"]) for s in slides[:3]] + heads + [int(s["page"]) for s in slides[-2:]]

def _representative_pages(slides, limit):
    """全册均匀抽样，保证覆盖前中后，而不是固定取前 N 页。"""
    total = len(slides)
    if total <= limit:
        return [int(s["page"]) for s in slides]
    step = total / float(limit)
    return [int(slides[min(total - 1, int(i * step))]["page"]) for i in range(limit)]

def _fmt_pages(pages):
    pages = sorted(set(int(p) for p in pages))
    if not pages:
        return ""
    parts, start, prev = [], pages[0], pages[0]
    for p in pages[1:]:
        if p == prev + 1:
            prev = p
        else:
            parts.append(str(start) if start == prev else f"{start}-{prev}")
            start = prev = p
    parts.append(str(start) if start == prev else f"{start}-{prev}")
    return "、".join(parts)

def select_pages_for_question(slides, question):
    """整份课件提问的选页：关键词命中优先，预算内补相邻页/代表页。"""
    slides = sorted((s for s in slides if isinstance(s, dict)), key=lambda s: int(s.get("page") or 0))
    slides = [s for s in slides if 1 <= int(s.get("page") or 0) <= MAX_PAGES]
    by_page = {int(s["page"]): s for s in slides}
    total = len(slides)
    page_refs, keywords = _extract_keywords(question)
    scores = _score_pages(slides, keywords, page_refs)
    ranked = sorted([int(s["page"]) for s in slides if scores.get(int(s["page"]), 0) > 0],
                    key=lambda p: (-scores[p], p))
    is_broad = bool(_BROAD_RE.search(question or ""))

    hits = len(set(page_refs) | set(ranked))
    cap = MAX_SELECTED_PAGES if is_broad else min(
        MAX_SELECTED_PAGES, max(min(hits, MAX_SELECTED_PAGES), min(hits + 6, SUPPLEMENT_LIMIT))
    )
    chosen, used_chars = [], 0
    def add(page):
        nonlocal used_chars
        if page not in by_page or page in chosen:
            return False
        if len(chosen) >= cap:
            return False
        n = len(_page_text(by_page[page]))
        if used_chars + n > MAX_CONTEXT_CHARS:
            return False
        chosen.append(page)
        used_chars += n
        return True

    # 1) 显式页码 + 关键词命中页优先（宽泛问题先留名额给全册代表页）
    for p in page_refs:
        add(p)
    for p in (ranked[:5] if is_broad else ranked):
        add(p)
    # 2) 宽泛问题：少量标题/大纲页 + 全册均匀代表页，保证前中后都有覆盖
    if is_broad:
        for p in _outline_pages(slides):
            add(p)
        for p in _representative_pages(slides, MAX_SELECTED_PAGES):
            add(p)
    # 3) 相关页不够：补相邻页，再补全册均匀代表页/其他页
    if len(ranked) < MIN_SELECTED_PAGES or used_chars < MIN_SELECTED_CHARS:
        anchors = (page_refs + ranked)[:10]
        for delta in (1, -1, 2, -2):
            for a in anchors:
                add(a + delta)
    if len(chosen) < min(cap, total) or used_chars < MIN_SELECTED_CHARS:
        for p in _representative_pages(slides, cap):
            add(p)
        for p in by_page:
            add(p)

    chosen.sort()
    selected = [by_page[p] for p in chosen]
    if is_broad:
        desc = (f"整份课件（共 {total} 页；宽泛问题：按标题/大纲与代表性页面抽取，"
                f"送入 {len(chosen)} 页：第 {_fmt_pages(chosen)} 页，未逐页覆盖全部细节）")
    elif ranked:
        desc = (f"整份课件（共 {total} 页；关键词命中 {len(ranked)} 页，"
                f"送入 {len(chosen)} 页：第 {_fmt_pages(chosen)} 页）")
    else:
        desc = (f"整份课件（共 {total} 页；关键词未直接命中，已补充参考页 "
                f"{len(chosen)} 页：第 {_fmt_pages(chosen)} 页）")
    info = {"broad": is_broad, "ranked": ranked, "keywords": keywords,
            "page_refs": page_refs, "selected_pages": chosen, "total_pages": total}
    return selected, desc, info

def _parse_pages(scope, slides):
    if not scope or scope == "all":
        return None, ""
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
    slides = [s for s in slides if isinstance(s, dict)]
    if not slides:
        return {"ok": False, "message": "该课件没有可提取的文字内容，无法提问"}
    is_all = not scope or scope == "all"
    if is_all:
        selected, desc, info = select_pages_for_question(slides, question)
    else:
        selected, desc = _parse_pages(scope, slides)
        info = {"broad": False, "ranked": [], "keywords": [], "page_refs": [],
                "selected_pages": [int(s["page"]) for s in (selected or [])], "total_pages": len(slides)}
    if selected is None:
        return {"ok": False, "error_code": "invalid_page", "message": desc or "页码格式无效，请用如 2 或 1,3 或 2-4"}
    allowed = {int(s["page"]) for s in selected}
    text = "\n\n".join(f"【第{s['page']}页】\n{_page_text(s)}" for s in selected)
    extra = ""
    if is_all:
        if info["broad"]:
            extra = "本次为宽泛问题，请优先依据标题/大纲与代表性页面作答，并在回答开头用一句话说明所依据的页面范围。"
        elif not info["ranked"]:
            extra = "注意：本地关键词检索未命中明显相关页，下面仅提供参考页；若页面中没有直接依据，必须 covered=false，不要编造。"
    prompt = f"""你是“小北学习助手”。严格只根据下面课件页面内容回答，禁止使用课外知识或猜测。
如果所选页面未覆盖问题，必须 covered=false，answer写“当前课件所选页面未覆盖该问题。”。
source_pages 只能填写下面实际提供的页码，不能编造页码。
只返回 JSON：{{"covered":true,"answer":"回答","source_pages":[2]}}
范围：{desc}
{extra}
问题：{question}
课件：
{text}"""
    msgs = [
        {"role": "system", "content": "只基于提供的课件页面回答，只输出合法 JSON；没有依据就返回 covered=false。"},
        {"role": "user", "content": prompt}
    ]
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
            pages = [int(p) for p in pages if str(p).isdigit() and int(p) in allowed]
            if not covered:
                ans = ans or "当前课件所选页面未覆盖该问题。"
                pages = []
            elif info["broad"]:
                note = (f"范围说明：这是宽泛问题，本次依据课件标题/大纲与代表性页面作答"
                        f"（送入 {len(selected)}/{info['total_pages']} 页：第 {_fmt_pages(sorted(allowed))} 页），未逐页覆盖全部细节。")
                ans = note + ("\n\n" + ans if ans else "")
            return {"ok": True, "covered": covered, "answer": ans, "source_pages": pages, "scope_desc": desc}
        last = "AI 返回格式异常，请重试"
    return {"ok": False, "message": last or "提问失败"}