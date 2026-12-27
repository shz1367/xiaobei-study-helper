import os, sys, json, py_compile
from pathlib import Path

BASE = Path(r"C:\Users\LENOVO\Desktop\xiaobei-study-helper")
os.chdir(str(BASE))
WEB = BASE / "web"
WEB.mkdir(exist_ok=True)

# 1. 保留已有配置（API Key 只从环境变量读取，不写入源码）
cfg_path = BASE / "config.json"
cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
key = os.environ.get("DEEPSEEK_API_KEY", cfg.get("api_key", ""))
cfg = {"api_key": key, "base_url": cfg.get("base_url", "https://api.deepseek.com"), "model": cfg.get("model", "deepseek-chat")}
cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

# 2. 重写 app.py，改用内置 HTTP 服务加载页面，保证 pywebview 桥接一定注入
app_py = r"""import os, sys
from pathlib import Path
import webview
from api import Api

BASE_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
os.chdir(str(BASE_DIR))

def main():
    api = Api()
    win = webview.create_window(
        "小北学习助手",
        url="web/index.html",
        js_api=api,
        width=1180,
        height=780,
        min_size=(960, 640)
    )
    api.set_window(win)
    webview.start(http_server=True)

if __name__ == "__main__":
    main()
"""
(BASE / "app.py").write_text(app_py, encoding="utf-8")

# 3. 修复 api.py 中残留的 self.window
api_file = BASE / "api.py"
if api_file.exists():
    t = api_file.read_text(encoding="utf-8")
    t = t.replace("self.window", "self._window")
    api_file.write_text(t, encoding="utf-8")

# 4. 保证 index.html 引用了 app.js
idx_file = WEB / "index.html"
if idx_file.exists():
    html = idx_file.read_text(encoding="utf-8")
    if 'src="app.js"' not in html and "src='app.js'" not in html:
        html = html.replace("</body>", '<script src="app.js"></script>\n</body>')
        idx_file.write_text(html, encoding="utf-8")

# 5. 重写完整可用的 web/app.js
app_js = r"""const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, m => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[m]));
let state = { ppts: [], docs: [], curPpt: null, curDoc: null, curAsk: null, filter: "" };
let bound = false, started = false;

function toast(m, type = "") {
  const d = document.createElement("div");
  d.className = "toast " + type;
  d.textContent = m;
  const box = $("#toast-container");
  if (box) box.appendChild(d);
  setTimeout(() => d.remove(), 3000);
}

function switchView(id) {
  $$(".view").forEach(v => v.classList.remove("active"));
  const t = document.getElementById(id);
  if (t) t.classList.add("active");
  $$(".nav-item").forEach(b => b.classList.toggle("active", b.dataset.target === id));
}

async function callApi(fn, ...args) {
  if (!window.pywebview || !window.pywebview.api) {
    toast("接口还没准备好，请稍等再试", "error");
    return { ok: false, message: "接口未就绪" };
  }
  try {
    return await window.pywebview.api[fn](...args);
  } catch (e) {
    toast("操作异常：" + e, "error");
    return { ok: false, message: String(e) };
  }
}

function fillPptSelects() {
  const opts = state.ppts.map(p => `<option value="${p.id}">${esc(p.title)}（${p.slide_count}页）</option>`).join("");
  const docSel = $("#doc-ppt-select");
  const askSel = $("#ask-ppt-select");
  if (!docSel || !askSel) return;
  const prevDoc = docSel.value, prevAsk = askSel.value;
  docSel.innerHTML = `<option value="">-- 请选择课件 --</option>` + opts;
  askSel.innerHTML = `<option value="">-- 请选择课件 --</option>` + opts;
  if (prevDoc) docSel.value = prevDoc;
  if (prevAsk) askSel.value = prevAsk;
  updateAskPagesHint();
}

function updateAskPagesHint() {
  const sel = $("#ask-ppt-select");
  if (!sel) return;
  const p = state.ppts.find(x => x.id === Number(sel.value || 0));
  const el = $("#ask-ppt-pages");
  if (el) el.textContent = p ? `当前课件共 ${p.slide_count} 页` : "";
}

async function loadPpts() {
  const res = await callApi("list_ppts");
  if (!res.ok) return;
  state.ppts = res.items || [];
  const list = $("#ppt-list");
  if (!list) return;
  if (!state.ppts.length) {
    list.innerHTML = `<div class="empty">还没有导入课件。点击右上角“导入 PPT”或“载入示例课件”。</div>`;
  } else {
    list.innerHTML = state.ppts.map(p => {
      const failed = p.parse_status === "failed";
      return `<div class="card">
        <div>
          <div class="card-title">${esc(p.title)}</div>
          <div class="card-meta">共 ${p.slide_count} 页 · ${esc(p.created_at)}</div>
          <div style="margin-top:8px;">${failed ? `<span class="badge badge-fail">未提取到文字，可能为图片版PPT</span>` : `<span class="badge badge-ok">解析成功</span>`}</div>
        </div>
        <div class="card-actions">
          <button class="btn btn-secondary" onclick="openPptDetail(${p.id})">查看详情</button>
          <button class="btn btn-danger" onclick="deletePpt(${p.id})">删除</button>
        </div>
      </div>`;
    }).join("");
  }
  fillPptSelects();
}

async function openPptDetail(id) {
  const res = await callApi("get_ppt", id);
  if (!res.ok) { toast(res.message || "打开失败", "error"); return; }
  const p = res.item;
  state.curPpt = p;
  $("#ppt-detail-title").textContent = p.title;
  $("#ppt-detail-meta").textContent = `共 ${p.slide_count} 页 · ${p.created_at}`;
  const alertEl = $("#ppt-detail-alert");
  const slidesEl = $("#ppt-slides");
  if (p.parse_status === "failed") {
    alertEl.textContent = "未提取到文字：这份课件可能是图片版PPT，当前版本不支持 OCR。";
    alertEl.classList.remove("hidden");
  } else {
    alertEl.classList.add("hidden");
  }
  slidesEl.innerHTML = (p.slides || []).length
    ? p.slides.map(s => `<div class="slide-card"><div class="slide-title">第 ${s.page} 页</div><div class="slide-text">${esc(s.text || "（本页无文字）")}</div></div>`).join("")
    : `<div class="empty">没有可显示的文字内容。</div>`;
  switchView("view-ppt-detail");
}

async function deletePpt(id) {
  if (!confirm("确定删除这份课件吗？关联的学习文档和疑惑也会一并删除。")) return;
  const res = await callApi("delete_ppt", id);
  if (res.ok) { toast(res.message, "success"); loadPpts(); loadDocs(); loadDoubts(); }
  else toast(res.message || "删除失败", "error");
}

async function loadDocs() {
  const res = await callApi("list_docs");
  if (!res.ok) return;
  state.docs = res.items || [];
  const list = $("#doc-list");
  if (!list) return;
  if (!state.docs.length) {
    list.innerHTML = `<div class="empty">还没有学习文档。选择课件后点击“生成学习文档”。</div>`;
  } else {
    list.innerHTML = state.docs.map(d => `<div class="card">
      <div>
        <div class="card-title">${esc(d.title)}</div>
        <div class="card-meta">关联课件：${esc(d.ppt_title || "未知")} · ${esc(d.created_at)}</div>
      </div>
      <div class="card-actions">
        <button class="btn btn-secondary" onclick="openDocDetail(${d.id})">查看详情</button>
        <button class="btn btn-danger" onclick="deleteDoc(${d.id})">删除</button>
      </div>
    </div>`).join("");
  }
}

async function openDocDetail(id) {
  const res = await callApi("get_doc", id);
  if (!res.ok) { toast(res.message || "打开失败", "error"); return; }
  const d = res.item;
  state.curDoc = d;
  $("#doc-detail-title").textContent = d.title;
  $("#doc-detail-meta").textContent = `关联课件：${d.ppt_title || "未知"} · ${d.created_at}`;
  const c = d.content || {};
  let html = "";
  if (c.summary) html += `<div class="doc-section"><h3>课程概述</h3><div class="slide-text">${esc(c.summary)}</div></div>`;
  (c.sections || []).forEach(sec => {
    const pages = (sec.source_pages || []).join("、");
    html += `<div class="doc-section"><h3>${esc(sec.heading || "章节")}</h3><ul>${(sec.points || []).map(pt => `<li>${esc(pt)}</li>`).join("")}</ul>${pages ? `<div class="source-line">来源页：第 ${esc(pages)} 页</div>` : ""}</div>`;
  });
  if ((c.review_questions || []).length) {
    html += `<div class="doc-section"><h3>复习思考</h3><ul>${c.review_questions.map(q => `<li>${esc(q)}</li>`).join("")}</ul></div>`;
  }
  $("#doc-detail-body").innerHTML = html || `<div class="empty">文档内容为空。</div>`;
  switchView("view-doc-detail");
}

async function deleteDoc(id) {
  if (!confirm("确定删除这份学习文档吗？")) return;
  const res = await callApi("delete_doc", id);
  if (res.ok) { toast(res.message, "success"); loadDocs(); }
  else toast(res.message || "删除失败", "error");
}

function buildDocPlainText(d) {
  const c = d.content || {};
  let lines = [d.title || "学习文档", ""];
  if (c.summary) lines.push("课程概述：", c.summary, "");
  (c.sections || []).forEach(sec => {
    lines.push("【" + (sec.heading || "章节") + "】");
    (sec.points || []).forEach(pt => lines.push("- " + pt));
    if ((sec.source_pages || []).length) lines.push("来源页：第 " + sec.source_pages.join("、") + " 页");
    lines.push("");
  });
  if ((c.review_questions || []).length) {
    lines.push("复习思考：");
    c.review_questions.forEach(q => lines.push("- " + q));
  }
  return lines.join("\n");
}

async function loadDoubts() {
  const res = await callApi("list_doubts", state.filter);
  if (!res.ok) return;
  const items = res.items || [];
  const list = $("#doubt-list");
  if (!list) return;
  if (!items.length) {
    list.innerHTML = `<div class="empty">疑惑本还是空的。可以在“课件提问”里存进来。</div>`;
    return;
  }
  list.innerHTML = items.map(q => {
    const resolved = q.status === "resolved";
    return `<div class="card" style="align-items:flex-start;">
      <div style="flex:1;">
        <div class="card-title">${esc(q.question)}</div>
        <div class="card-meta">关联课件：${esc(q.ppt_title || "未知")} · 范围：${esc(q.page_scope || "整份")} · ${esc(q.created_at)}</div>
        <div class="answer-box" style="font-size:13px;">${esc(q.answer || "（暂无回答）")}</div>
        ${q.source_pages ? `<div class="source-line">来源页：${esc(q.source_pages)}</div>` : ""}
        <div style="margin-top:8px;"><span class="badge ${resolved ? "badge-ok" : "badge-warn"}">${resolved ? "已解决" : "未解决"}</span></div>
      </div>
      <div class="card-actions">
        <button class="btn btn-secondary" onclick="toggleDoubt(${q.id})">${resolved ? "恢复未解决" : "标记已解决"}</button>
        <button class="btn btn-danger" onclick="deleteDoubt(${q.id})">删除</button>
      </div>
    </div>`;
  }).join("");
}

async function toggleDoubt(id) {
  const res = await callApi("toggle_doubt", id);
  if (res.ok) { toast(res.message, "success"); loadDoubts(); }
  else toast(res.message || "操作失败", "error");
}

async function delete