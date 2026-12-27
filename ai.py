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

# ===== 课件提问：中英文概念/术语原文定位 + 全册检索（覆盖 1~300 页） =====
MAX_PAGES = 300
MAX_CONTEXT_CHARS = 12000     # 单次送入模型的课件正文总字数上限
MAX_PAGE_CHARS = 1600         # 单页正文截断上限，避免个别超长页独占预算
MAX_SELECTED_PAGES = 30       # 单次最多送入模型的页数（宽泛问题/命中页多时）
SUPPLEMENT_LIMIT = 12         # 窄问题相关页少时，最多补充到 12 页，避免稀释重点
MIN_SELECTED_PAGES = 5        # 相关页不足时的补充目标页数
MIN_SELECTED_CHARS = 1800     # 相关页不足时的补充目标字数
MAX_EVIDENCE_ITEMS = 8        # 回答开头最多列出的原文出处条数
MAX_EVIDENCE_QUOTE = 180      # 单条原文摘录最大字数

_NORM_MAP = str.maketrans({
    "’": "'", "‘": "'", "“": '"', "”": '"',
    "¹": "1", "²": "2", "³": "3", "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4",
    "×": "x", "·": ".", "－": "-", "—": "-", "–": "-", "　": " ", "\t": " "
})

def _normalize_text(s):
    """统一大小写、引号、上下标和空白，便于中英文与公式匹配。"""
    return re.sub(r"\s+", " ", str(s or "").translate(_NORM_MAP)).strip().lower()

# 中文提问措辞：只剥离两端的问题框架，不破坏「光合作用」「和平」这类概念本身
_CN_FRAME_PREFIX = [
    "请问", "告诉我", "帮我一下", "帮我", "这份课件", "这份", "这页", "整份", "全部",
    "什么叫", "什么是", "总结", "概括", "梳理", "介绍", "说明", "讲讲", "关于", "有关", "一下"
]
_CN_FRAME_SUFFIX = [
    "是什么意思", "的定义是什么", "的含义是什么", "的解释是什么", "的作用是什么",
    "的区别是什么", "怎么理解", "怎么解释", "如何理解", "如何解释", "讲了什么",
    "表示什么", "代表什么", "是什么", "有哪些", "有什么", "怎么样", "为什么",
    "的意思", "的含义", "的定义", "的解释", "的翻译", "的用法", "的作用", "的区别",
    "中文意思", "英文意思", "课件", "的", "吗", "呢", "吧", "啊"
]
_CN_FRAME_WHOLE = {
    "请", "问", "一下", "总结", "概括", "梳理", "介绍", "说明", "讲讲", "关于", "有关",
    "含义", "定义", "解释", "翻译", "意思", "区别", "作用", "用法", "例句", "课件",
    "整份", "全部", "所有", "主要", "具体", "重点", "内容", "部分", "是什么", "什么叫",
    "什么是", "有哪些", "有什么", "为什么", "怎么样", "是什么意思", "表示什么", "代表什么"
}
_CN_SPLIT_RE = re.compile(r"(?<=[\u4e00-\u9fff]{2})(?:和|与|或|以及|、)(?=[\u4e00-\u9fff]{2})")
_EN_FRAME_LEAD = {
    "what", "which", "how", "why", "when", "where", "who", "does", "do", "is", "are",
    "was", "were", "can", "could", "would", "should", "please", "tell", "me", "explain",
    "define", "translate", "the", "a", "an", "this", "that", "word", "phrase", "sentence",
    "term", "meaning", "mean", "means", "of", "in", "for", "about", "to", "with", "say"
}
_EN_FRAME_TAIL = {
    "mean", "means", "meaning", "explain", "definition", "translate", "translation",
    "please", "ppt", "slide", "slides", "page", "pages", "in", "of", "the", "a", "an"
}
_EN_STOP_WORDS = {
    "a", "an", "the", "of", "to", "in", "on", "at", "for", "and", "or", "is", "are",
    "was", "were", "be", "been", "do", "does", "did", "what", "which", "who", "whom",
    "how", "why", "when", "where", "can", "could", "would", "should", "about", "with",
    "from", "by", "it", "its", "this", "that", "these", "those", "please", "tell", "me",
    "summarize", "summary", "overview", "main", "all", "whole", "ppt", "slide", "slides",
    "page", "pages", "mean", "meaning", "word", "phrase", "sentence", "term", "explain",
    "define", "translate", "translation", "say", "tell"
}
_BROAD_RE = re.compile(
    r"总结|概括|梳理|大纲|目录|整体|整份|全部内容|主要内容|讲了什么|讲什么|概览|综述|框架|重点|复习|overview|summary|summarize",
    re.I
)
_QUOTE_RE = re.compile(r"[「『“‘\"]([^」』”’\"]{2,120})[」』”’\"]")
_EN_RUN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_'’+\-./=²³×·\s]{0,120}")
_FORMULA_RE = re.compile(
    r"(?<![A-Za-z0-9\u4e00-\u9fff])([A-Za-z0-9²³₂₃+\-*/=^×÷<>≤≥≈±%°℃√()\[\]]{2,24})(?![A-Za-z0-9\u4e00-\u9fff])"
)

def _trim_cn_frame(s):
    """只从两端剥离提问措辞，保留概念本身。"""
    s = str(s or "").strip()
    changed = True
    while changed and s:
        changed = False
        if s in _CN_FRAME_WHOLE:
            return ""
        for w in _CN_FRAME_PREFIX:
            if s.startswith(w):
                s = s[len(w):].strip()
                changed = True
                break
        if s in _CN_FRAME_WHOLE:
            return ""
        for w in _CN_FRAME_SUFFIX:
            if s.endswith(w):
                s = s[:-len(w)].strip()
                changed = True
                break
    return "" if s in _CN_FRAME_WHOLE else s

def _clean_en_phrase(run):
    words = _normalize_text(run).split()
    while words and words[0] in _EN_FRAME_LEAD:
        words.pop(0)
    while words and words[-1] in _EN_FRAME_TAIL and len(words) > 2:
        words.pop()
    return " ".join(words).strip(" .,;:!?")

def _analyze_question(question):
    """提取提问对象（targets）、检索关键词（keywords）、显式页码与是否宽泛问题。"""
    q = str(question or "")
    page_refs = []
    for m in re.finditer(r"第\s*(\d{1,3})\s*页", q):
        n = int(m.group(1))
        if 1 <= n <= MAX_PAGES and n not in page_refs:
            page_refs.append(n)
    q = re.sub(r"第\s*\d{1,3}\s*页", " ", q)
    is_broad = bool(_BROAD_RE.search(q))

    targets = {}      # term -> {"term":..., "kind":..., "weight":...}
    keywords = {}     # term -> weight
    def add_target(term, kind, weight):
        t = _normalize_text(term).strip(" .,;:!?，。；：！？、")
        if not t or len(t) < 2:
            return
        old = targets.get(t)
        if not old or old["weight"] < weight:
            targets[t] = {"term": t, "kind": kind, "weight": weight}
        keywords[t] = max(keywords.get(t, 0.0), weight)
    def add_keyword(term, weight):
        t = _normalize_text(term).strip(" .,;:!?，。；：！？、")
        if t and len(t) >= 2:
            keywords[t] = max(keywords.get(t, 0.0), weight)

    # 1) 引号内的原句/原词优先当作精确提问对象
    for quoted in _QUOTE_RE.findall(q):
        add_target(quoted, "quoted", 4.0)
    q_no_quote = _QUOTE_RE.sub(" ", q)

    # 2) 英文单词/短语/句子（大小写不敏感，保留短语内部虚词）
    for m in _EN_RUN_RE.finditer(q_no_quote):
        phrase = _clean_en_phrase(m.group())
        if len(phrase) >= 2 and phrase not in _EN_FRAME_LEAD and phrase not in _EN_FRAME_TAIL:
            kind = "sentence" if len(phrase.split()) >= 4 else "english"
            add_target(phrase, kind, 3.5)
            for w in phrase.split():
                if w not in _EN_STOP_WORDS and len(w) >= 2:
                    add_keyword(w, 1.2)

    # 3) 中文术语/概念/句子（先剔除英文段，再按标点切段并剥离两端提问措辞）
    q_for_cn = _EN_RUN_RE.sub(" ", q_no_quote)
    for seg in re.split(r"[，。！？；、,.!?;:\s\"'「」『』“”‘’()（）\[\]]+", q_for_cn):
        for piece in _CN_SPLIT_RE.split(seg):
            if not re.search(r"[\u4e00-\u9fff]", piece):
                continue
            term = _trim_cn_frame(piece)
            if len(term) >= 2:
                add_target(term, "chinese", 3.0)
                if len(term) >= 4:
                    for n in (2, 3):
                        for i in range(len(term) - n + 1):
                            add_keyword(term[i:i + n], 1.0)

    # 4) 缩写、符号与公式名称（ATP、DNA、E=mc²、H₂O、C++、O(n²) 等）
    for m in _FORMULA_RE.finditer(q_no_quote):
        token = _normalize_text(m.group(1)).strip(" .,;:!?")
        if len(token) < 2:
            continue
        has_symbol = bool(re.search(r"[=+\-*/^×÷<>≤≥≈±%°℃√()\[\]]", token))
        has_digit = bool(re.search(r"\d", token))
        all_caps_abbr = bool(re.fullmatch(r"[a-z]{2,6}", token)) and m.group(1).isupper()
        if (has_symbol or has_digit or all_caps_abbr) and token not in _EN_FRAME_LEAD and token not in _EN_FRAME_TAIL:
            add_target(token, "formula", 3.5)

    target_list = sorted(targets.values(), key=lambda t: (-t["weight"], t["term"]))
    return {
        "targets": target_list,
        "keywords": sorted(keywords.items(), key=lambda x: -x[1]),
        "page_refs": page_refs,
        "broad": is_broad
    }

def _term_regex(term):
    """英文按词边界匹配，中文按子串匹配；短语内空白可变，大小写不敏感。"""
    t = _normalize_text(term)
    if not t:
        return None
    body = r"\s+".join(re.escape(p) for p in re.split(r"\s+", t))
    prefix = r"(?<![A-Za-z0-9_])" if re.match(r"[a-z0-9]", t) else ""
    suffix = r"(?![A-Za-z0-9_])" if re.search(r"[a-z0-9]$", t) else ""
    return re.compile(prefix + body + suffix)

def _page_text(slide):
    text = str(slide.get("text") or "").strip()
    if len(text) > MAX_PAGE_CHARS:
        text = text[:MAX_PAGE_CHARS] + "…（本页内容过长，已截断）"
    return text

def _score_pages(slides, keywords, page_refs, targets):
    """用中英文词边界/子串规则给全部页面打分。"""
    target_terms = {t["term"]: t["weight"] for t in targets}
    compiled = {}
    for term, weight in keywords:
        rx = _term_regex(term)
        if rx:
            compiled[term] = (rx, weight)
    scores = {}
    for s in slides:
        p = int(s.get("page") or 0)
        raw = _page_text(s)
        norm = _normalize_text(raw)
        if not norm:
            scores[p] = 0.0
            continue
        head = " ".join(_normalize_text(ln) for ln in raw.splitlines()[:2] if ln.strip())
        score = 0.0
        for term, (rx, weight) in compiled.items():
            c = len(rx.findall(norm))
            if not c:
                continue
            w = weight * (2.0 if term in target_terms else 1.0)
            score += w * min(c, 3)
            if rx.search(head):
                score += w * 1.5
        if p in page_refs:
            score += 25.0
        scores[p] = round(score, 2)
    return scores

def find_original_evidence(slides, targets, max_occurrences=MAX_EVIDENCE_ITEMS):
    """在本地页面中定位提问对象的原文出处：[{page, term, quote}]。"""
    if not targets:
        return []
    checks = [(t["term"], _term_regex(t["term"])) for t in targets]
    checks = [(term, rx) for term, rx in checks if rx]
    evidence, seen = [], set()
    for s in sorted(slides, key=lambda x: int(x.get("page") or 0)):
        page = int(s.get("page") or 0)
        raw = str(s.get("text") or "")
        norm = _normalize_text(raw)
        if not norm:
            continue
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        for term, rx in checks:
            if not rx.search(norm):
                continue
            quote = ""
            for ln in lines:
                if rx.search(_normalize_text(ln)):
                    quote = ln if len(ln) <= MAX_EVIDENCE_QUOTE else ln[:MAX_EVIDENCE_QUOTE] + "…"
                    break
            if not quote:
                continue
            key = (page, term, quote)
            if key in seen:
                continue
            seen.add(key)
            evidence.append({"page": page, "term": term, "quote": quote})
            if len(evidence) >= max_occurrences:
                return evidence
    return evidence

def _format_evidence_block(evidence):
    lines = ["【课件原文出处】"]
    for e in evidence:
        lines.append(f"- 第 {e['page']} 页：「{e['term']}」原文：{e['quote']}")
    return "\n".join(lines)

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
    """整份课件提问的选页：原文命中页与关键词命中页优先，预算内补相邻页/代表页。"""
    slides = sorted((s for s in slides if isinstance(s, dict)), key=lambda s: int(s.get("page") or 0))
    slides = [s for s in slides if 1 <= int(s.get("page") or 0) <= MAX_PAGES]
    by_page = {int(s["page"]): s for s in slides}
    total = len(slides)
    q = _analyze_question(question)
    page_refs, keywords, targets, is_broad = q["page_refs"], q["keywords"], q["targets"], q["broad"]
    scores = _score_pages(slides, keywords, page_refs, targets)
    ranked = sorted([int(s["page"]) for s in slides if scores.get(int(s["page"]), 0) > 0],
                    key=lambda p: (-scores[p], p))
    evidence = find_original_evidence(slides, targets)
    evidence_pages = sorted({e["page"] for e in evidence})

    hits = len(set(page_refs) | set(ranked) | set(evidence_pages))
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

    # 1) 原文命中页 + 显式页码 + 关键词命中页优先
    for p in evidence_pages:
        add(p)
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
        anchors = (evidence_pages + page_refs + ranked)[:10]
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
    elif evidence_pages:
        desc = (f"整份课件（共 {total} 页；原文命中 {len(evidence_pages)} 页，"
                f"送入 {len(chosen)} 页：第 {_fmt_pages(chosen)} 页）")
    elif ranked:
        desc = (f"整份课件（共 {total} 页；关键词命中 {len(ranked)} 页，"
                f"送入 {len(chosen)} 页：第 {_fmt_pages(chosen)} 页）")
    else:
        desc = (f"整份课件（共 {total} 页；关键词未直接命中，已补充参考页 "
                f"{len(chosen)} 页：第 {_fmt_pages(chosen)} 页）")
    info = {"broad": is_broad, "ranked": ranked, "keywords": keywords,
            "page_refs": page_refs, "targets": [t["term"] for t in targets],
            "evidence": evidence, "selected_pages": chosen, "total_pages": total}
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
    q = _analyze_question(question)
    targets = q["targets"]
    if is_all:
        selected, desc, info = select_pages_for_question(slides, question)
    else:
        selected, desc = _parse_pages(scope, slides)
        info = {"broad": False, "ranked": [], "keywords": [], "page_refs": [],
                "targets": [t["term"] for t in targets], "evidence": [],
                "selected_pages": [int(s["page"]) for s in (selected or [])], "total_pages": len(slides)}
    if selected is None:
        return {"ok": False, "error_code": "invalid_page", "message": desc or "页码格式无效，请用如 2 或 1,3 或 2-4"}
    allowed = {int(s["page"]) for s in selected}
    if not is_all:
        info["evidence"] = find_original_evidence(selected, targets)
    evidence = [e for e in info["evidence"] if e["page"] in allowed]
    target_names = "、".join(t["term"] for t in targets[:3])

    # A. 有明确提问对象，但全册/所选页完全找不到原文 → 明确判未覆盖，不调用模型、不编造
    if targets and not evidence:
        ans = f"课件未覆盖：当前课件所选页面中未找到「{target_names}」相关内容。"
        if not is_all:
            other = find_original_evidence(slides, targets, max_occurrences=1)
            if other:
                ans += f"（指定页码范围内未出现，但课件第 {other[0]['page']} 页有相关内容，可改用整份提问。）"
        return {"ok": True, "covered": False, "answer": ans, "source_pages": [], "scope_desc": desc}

    text = "\n\n".join(f"【第{s['page']}页】\n{_page_text(s)}" for s in selected)

    # B. 本地定位到原文 → 覆盖判定由本地证据确定，模型只负责「知识解释/拓展」
    if targets and evidence:
        ev_block = _format_evidence_block(evidence)
        ev_pages = sorted({e["page"] for e in evidence})
        found_terms = {e["term"] for e in evidence}
        missing = [t["term"] for t in targets if t["term"] not in found_terms]
        missing_note = ("未在课件中找到的提问词：" + "、".join(missing) + "；不要编造它们的课件内容。") if missing else ""
        prompt = f"""你是“小北学习助手”。下面「本地已核实的课件原文出处」由程序从课件中定位，请只写【知识解释/拓展】部分。
要求：
1. 结合课件原文与语境，先解释/翻译/说明提问概念在课件中的含义，再可补充通用词义或学科知识帮助理解。
2. 必须明确区分「课件原文出处」与「知识解释/拓展」：补充的课外知识要写明属于拓展，不能说成课件原文。
3. 不要重复大段原文，不要编造课件里没有的内容，source_pages 只能是下面实际提供的页码。
{missing_note}
只返回 JSON：{{"covered":true,"answer":"知识解释/拓展内容","source_pages":[{ev_pages[0]}]}}
范围：{desc}
问题：{question}
【本地已核实的课件原文出处】
{ev_block}
【送入模型的课件页面】
{text}"""
        msgs = [
            {"role": "system", "content": "严格区分课件原文与知识拓展，只输出合法 JSON。"},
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
                explanation = str(d.get("answer") or "").strip()
                pages = d.get("source_pages") or []
                if not isinstance(pages, list):
                    pages = []
                model_pages = [int(p) for p in pages if str(p).isdigit() and int(p) in allowed]
                final_pages = sorted(set(ev_pages) | set(model_pages))
                final_ans = ev_block + "\n\n【知识解释/拓展】\n" + (explanation or "以上为课件原文出处，请结合上下文理解。")
                return {"ok": True, "covered": True, "answer": final_ans,
                        "source_pages": final_pages, "scope_desc": desc}
            last = "AI 返回格式异常，请重试"
        return {"ok": False, "message": last or "提问失败"}

    # C. 宽泛问题 / 无具体提问对象 → 整份检索或指定页问答，范围说明由模型在回答中给出
    extra = ""
    if is_all and info["broad"]:
        extra = "本次为宽泛问题，请优先依据标题/大纲与代表性页面作答，并在回答开头用一句话说明所依据的页面范围。"
    prompt = f"""你是“小北学习助手”。严格只根据下面课件页面内容回答，禁止编造课件里没有的内容。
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
