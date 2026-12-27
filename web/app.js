const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (m) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));

const state = {
  ppts: [],
  docs: [],
  doubts: [],
  doubtTotal: 0,
  currentPpt: null,
  currentDoc: null,
  currentAsk: null,
  doubtFilter: ''
};

let bound = false;
let booted = false;

function toast(msg, type) {
  const box = $('#toast-container');
  if (!box) { alert(msg); return; }
  const d = document.createElement('div');
  d.className = 'toast' + (type ? ' ' + type : '');
  d.textContent = msg;
  box.appendChild(d);
  setTimeout(() => d.remove(), 3400);
}

function flashBtn(btn, kind) {
  if (!btn) return;
  btn.classList.add(kind === 'ok' ? 'is-ok' : 'is-err');
  setTimeout(() => btn.classList.remove('is-ok', 'is-err'), 1300);
}

async function withBusy(btn, busyText, action, successMsg) {
  const label = btn ? btn.textContent : '';
  if (btn) { btn.dataset.label = label; btn.disabled = true; btn.textContent = busyText; btn.classList.add('is-busy'); }
  let r;
  try {
    r = await action();
  } catch (e) {
    r = { ok: false, message: String(e) };
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = btn.dataset.label || label; btn.classList.remove('is-busy'); }
  }
  if (!r || r.cancelled) return r;
  if (r.ok) {
    if (successMsg) toast(typeof successMsg === 'function' ? successMsg(r) : successMsg, 'success');
    flashBtn(btn, 'ok');
  } else {
    toast((r && r.message) || '小北没成功，请稍后再试', 'error');
    flashBtn(btn, 'err');
  }
  return r;
}

function setNote(el, text, kind) {
  if (!el) return;
  if (!text) { el.textContent = ''; el.className = 'inline-note hidden'; return; }
  el.textContent = text;
  el.className = 'inline-note ' + (kind ? 'note-' + kind : 'note-info');
}

async function call(fn, ...args) {
  const api = window.pywebview && window.pywebview.api;
  if (!api) return { ok: false, message: '小北还没准备好，请稍等一下' };
  try {
    return await api[fn](...args);
  } catch (e) {
    return { ok: false, message: String(e) };
  }
}

function showView(id) {
  $$('.view').forEach(v => v.classList.remove('active'));
  const target = document.getElementById(id);
  if (target) target.classList.add('active');
  const parent = id === 'view-ppt-detail' ? 'view-ppts' : (id === 'view-doc-detail' ? 'view-docs' : id);
  $$('.nav-item').forEach(b => b.classList.toggle('active', b.dataset.target === parent));
}

function refreshWelcome() {
  const emptyAll = !state.ppts.length && !state.docs.length && !state.doubtTotal;
  $('#welcome').classList.toggle('hidden', !emptyAll);
  $('#ppts-header').classList.toggle('hidden', emptyAll);
  const pptEmpty = $('#ppt-empty');
  if (!state.ppts.length && !emptyAll) {
    pptEmpty.innerHTML = '<strong>课件列表是空的</strong>点右上角「导入 PPT 课件」或「载入示例课件」，就能继续整理和提问。';
    pptEmpty.classList.remove('hidden');
  } else {
    pptEmpty.classList.add('hidden');
  }
  const docsEmpty = $('#docs-empty');
  if (!state.docs.length) {
    const hint = state.ppts.length ? '选一份课件，点下方「生成学习文档」，小北帮你理出重点。' : '先去「PPT 课件」导入一份课件，再来生成学习文档。';
    docsEmpty.innerHTML = '<strong>还没有学习文档</strong>' + hint;
    docsEmpty.classList.remove('hidden');
  } else docsEmpty.classList.add('hidden');
  const askEmpty = $('#ask-empty');
  if (!state.ppts.length) {
    askEmpty.innerHTML = '<strong>还没选好课件</strong>先去「PPT 课件」导入或载入示例课件，再回来提问。';
    askEmpty.classList.remove('hidden');
  } else askEmpty.classList.add('hidden');
}

function fillSelects() {
  const opts = '<option value="">-- 请选择课件 --</option>' + state.ppts.map(p => `<option value="${p.id}">${esc(p.title)}（${p.slide_count}页）</option>`).join('');
  const docSel = $('#doc-ppt-select');
  const askSel = $('#ask-ppt-select');
  if (!docSel || !askSel) return;
  const dv = docSel.value;
  const av = askSel.value;
  docSel.innerHTML = opts;
  askSel.innerHTML = opts;
  if (dv) docSel.value = dv;
  if (av) askSel.value = av;
  updateAskHint();
}

function updateAskHint() {
  const sel = $('#ask-ppt-select');
  if (!sel) return;
  const p = state.ppts.find(x => x.id === Number(sel.value || 0));
  const el = $('#ask-ppt-pages');
  if (el) el.textContent = p ? `当前课件共 ${p.slide_count} 页` : (state.ppts.length ? '请先选一份课件' : '暂无课件');
}

async function loadPpts() {
  const r = await call('list_ppts');
  if (!r || !r.ok) {
    if (r && r.message) toast(r.message, 'error');
    return;
  }
  state.ppts = r.items || [];
  const list = $('#ppt-list');
  if (list) {
    list.innerHTML = state.ppts.map(p => {
      const failed = p.parse_status === 'failed';
      const missing = p.file_exists === false;
      const status = failed
        ? '<div class="row-note warn">未提取到文字 · 可能是图片版 PPT，暂不支持 OCR</div>'
        : missing
          ? '<div class="row-note warn">原课件文件已删除 · 已提取的文字仍可查看和提问</div>'
          : '<div class="row-note ok">解析成功</div>';
      return `<div class="row">
        <div class="row-main row-click" onclick="openPptDetail(${p.id})">
          <div class="row-title">${esc(p.title)}</div>
          <div class="row-meta">共 ${p.slide_count} 页 · ${esc(p.created_at)}</div>
          ${status}
        </div>
        <div class="row-actions">
          <button class="btn btn-text" onclick="openPptDetail(${p.id})">查看详情</button>
          <button class="btn btn-text danger" onclick="deletePpt(${p.id})">删除</button>
        </div>
      </div>`;
    }).join('');
  }
  fillSelects();
  refreshWelcome();
}

async function openPptDetail(id) {
  const r = await call('get_ppt', id);
  if (!r || !r.ok) { toast(r && r.message ? r.message : '没能打开这份课件', 'error'); return; }
  const p = r.item;
  state.currentPpt = p;
  $('#ppt-detail-title').textContent = p.title;
  $('#ppt-detail-meta').textContent = `共 ${p.slide_count} 页 · ${p.created_at}`;
  const alertEl = $('#ppt-detail-alert');
  if (p.parse_status === 'failed') {
    setNote(alertEl, '这份课件没提取到文字，可能是图片版 PPT，小北暂时读不了。建议换成文字版课件再试。', 'warn');
  } else if (p.file_exists === false) {
    setNote(alertEl, '原课件文件已不在本机，不过已提取的文字还在，可以继续查看、生成文档和提问。', 'warn');
  } else setNote(alertEl, '');
  const slides = p.slides || [];
  const slidesEl = $('#ppt-slides');
  if (!slides.length) {
    slidesEl.innerHTML = '<div class="empty-line"><strong>没有可显示的文字</strong>这份课件可能是图片版，小北暂时读不了，可以换一份文字版课件。</div>';
  } else {
    const emptyCount = slides.filter(s => !String(s.text || '').trim()).length;
    let note = '';
    if (emptyCount) note = `<div class="inline-note note-info" style="margin-bottom:6px;">其中 ${emptyCount} 页没有可提取的文字，已在对应页码标出。</div>`;
    slidesEl.innerHTML = note + slides.map(s => {
      const text = String(s.text || '').trim();
      return `<div class="slide-row"><div class="slide-no">第 ${s.page} 页</div><div class="slide-text${text ? '' : ' muted'}">${text ? esc(text) : '（本页无文字，可能是图片或空白页）'}</div></div>`;
    }).join('');
  }
  showView('view-ppt-detail');
}

async function deletePpt(id) {
  if (!confirm('确定删除这份课件吗？关联的学习文档和疑惑也会一并删除。')) return;
  const r = await withBusy(null, '', () => call('delete_ppt', id), '课件及关联内容已删除');
  if (r && r.ok) {
    await Promise.all([loadPpts(), loadDocs(), loadDoubts(state.doubtFilter)]);
  }
}

async function loadDocs() {
  const r = await call('list_docs');
  if (!r || !r.ok) return;
  state.docs = r.items || [];
  const list = $('#doc-list');
  if (list) {
    list.innerHTML = state.docs.map(d => `<div class="row">
      <div class="row-main row-click" onclick="openDocDetail(${d.id})">
        <div class="row-title">${esc(d.title)}</div>
        <div class="row-meta">关联课件：${esc(d.ppt_label || d.ppt_title || '原课件已删除')} · ${esc(d.created_at)}</div>
      </div>
      <div class="row-actions">
        <button class="btn btn-text" onclick="openDocDetail(${d.id})">查看详情</button>
        <button class="btn btn-text danger" onclick="deleteDoc(${d.id})">删除</button>
      </div>
    </div>`).join('');
  }
  refreshWelcome();
}

async function openDocDetail(id) {
  const r = await call('get_doc', id);
  if (!r || !r.ok) { toast(r && r.message ? r.message : '没能打开这份文档', 'error'); return; }
  const d = r.item;
  state.currentDoc = d;
  $('#doc-detail-title').textContent = d.title;
  $('#doc-detail-meta').textContent = `关联课件：${d.ppt_label || d.ppt_title || '原课件已删除'} · ${d.created_at}`;
  setNote($('#doc-detail-note'), d.ppt_missing ? '原课件已删除或文件不在本机，这份文档内容仍可查看和复制。' : '', 'warn');
  const c = d.content || {};
  let html = '';
  if (c.summary) html += `<div class="doc-section"><h3>课程概述</h3><div class="slide-text">${esc(c.summary)}</div></div>`;
  (c.sections || []).forEach(sec => {
    const pages = (sec.source_pages || []).join('、');
    html += `<div class="doc-section"><h3>${esc(sec.heading || '章节')}</h3><ul>${(sec.points || []).map(pt => `<li>${esc(pt)}</li>`).join('')}</ul>${pages ? `<div class="source-line">来源页：第 ${esc(pages)} 页</div>` : ''}</div>`;
  });
  if ((c.review_questions || []).length) {
    html += `<div class="doc-section"><h3>复习思考</h3><ul>${c.review_questions.map(q => `<li>${esc(q)}</li>`).join('')}</ul></div>`;
  }
  $('#doc-detail-body').innerHTML = html || '<div class="empty-line"><strong>文档内容为空</strong>可以回到列表删除后重新生成。</div>';
  showView('view-doc-detail');
}

async function deleteDoc(id) {
  if (!confirm('确定删除这份学习文档吗？')) return;
  const r = await withBusy(null, '', () => call('delete_doc', id), '学习文档已删除');
  if (r && r.ok) await Promise.all([loadDocs(), refreshWelcome()]);
}

function buildDocText(d) {
  const c = d.content || {};
  let lines = [d.title || '学习文档', ''];
  if (c.summary) lines.push('课程概述：', c.summary, '');
  (c.sections || []).forEach(sec => {
    lines.push('【' + (sec.heading || '章节') + '】');
    (sec.points || []).forEach(pt => lines.push('- ' + pt));
    if ((sec.source_pages || []).length) lines.push('来源页：第 ' + sec.source_pages.join('、') + ' 页');
    lines.push('');
  });
  if ((c.review_questions || []).length) {
    lines.push('复习思考：');
    c.review_questions.forEach(q => lines.push('- ' + q));
  }
  return lines.join('\n');
}

async function copyDoc() {
  if (!state.currentDoc) return;
  await withBusy($('#btn-copy-doc'), '复制中…', () => call('copy_text', buildDocText(state.currentDoc)));
}

async function generateDoc() {
  const sel = $('#doc-ppt-select');
  const id = sel && sel.value;
  const status = $('#doc-gen-status');
  if (!id) {
    toast(state.ppts.length ? '先选一份课件，小北才能整理文档' : '先去「PPT 课件」导入一份课件', 'error');
    return;
  }
  if (status) status.textContent = '小北正在整理，请稍候…';
  const r = await withBusy($('#btn-generate-doc'), '整理中…', () => call('generate_doc', Number(id)), (res) => res.message || '学习文档生成好了');
  if (status) status.textContent = '';
  if (r && r.ok) {
    await loadDocs();
    openDocDetail(r.doc_id);
  } else if (status && r && r.message) {
    status.textContent = '没生成成功：' + r.message + '，可以稍后再试。';
  }
}

async function loadDoubts(filter, silent) {
  const f = filter !== undefined ? filter : state.doubtFilter;
  const r = await call('list_doubts', f || null);
  if (!r || !r.ok) return;
  const items = r.items || [];
  const tot = await call('list_doubts', null);
  if (tot && tot.ok) state.doubtTotal = (tot.items || []).length;
  state.doubts = items;
  if (silent) { refreshWelcome(); return; }
  const list = $('#doubt-list');
  const empty = $('#doubt-empty');
  if (!list) return;
  if (!items.length) {
    let msg;
    if (f === 'unresolved') msg = '<strong>未解决的都清空了</strong>把新问题存进疑惑本，或回到已解决里回看。';
    else if (f === 'resolved') msg = '<strong>还没有已解决的问题</strong>在「课件提问」里弄懂一个问题时，可以把对应疑惑标记为已解决。';
    else msg = '<strong>疑惑本还是空的</strong>在「课件提问」里点「存进疑惑本」，就能把没弄懂的问题留在这里。';
    empty.innerHTML = msg;
    empty.classList.remove('hidden');
    list.innerHTML = '';
  } else {
    empty.classList.add('hidden');
    list.innerHTML = items.map(q => {
      const resolved = q.status === 'resolved';
      const pptLabel = q.ppt_title || '原课件已删除';
      return `<div class="row" style="align-items:flex-start;">
        <div class="row-main">
          <div class="row-title">${esc(q.question)}</div>
          <div class="row-meta">关联课件：${esc(pptLabel)}${q.ppt_missing ? '（原课件已删除）' : ''} · 范围：${esc(q.page_scope === 'all' || !q.page_scope ? '整份' : q.page_scope)} · ${esc(q.created_at)}</div>
          <div class="answer-box" style="font-size:13px;">${esc(q.answer || '（暂无回答）')}</div>
          ${q.source_pages ? `<div class="source-line">来源页：第 ${esc(q.source_pages)} 页</div>` : ''}
        </div>
        <div class="row-actions">
          <span class="tag ${resolved ? 'tag-ok' : 'tag-warn'}">${resolved ? '已解决' : '未解决'}</span>
          <button class="btn btn-text" onclick="toggleDoubt(${q.id})">${resolved ? '恢复未解决' : '标记已解决'}</button>
          <button class="btn btn-text danger" onclick="deleteDoubt(${q.id})">删除</button>
        </div>
      </div>`;
    }).join('');
  }
  refreshWelcome();
}

async function toggleDoubt(id) {
  const r = await withBusy(null, '', () => call('toggle_doubt', id));
  if (r && r.ok) await loadDoubts(state.doubtFilter);
}

async function deleteDoubt(id) {
  if (!confirm('确定删除这条疑惑吗？')) return;
  const r = await withBusy(null, '', () => call('delete_doubt', id), '疑惑已删除');
  if (r && r.ok) await loadDoubts(state.doubtFilter);
}

async function askQuestion() {
  const sel = $('#ask-ppt-select');
  const id = sel && sel.value;
  const qEl = $('#ask-question');
  const question = qEl && qEl.value.trim();
  const errBox = $('#ask-error');
  setNote(errBox, '');
  $('#ask-result').classList.add('hidden');

  if (!id) {
    const msg = state.ppts.length ? '先选一份课件，小北才能帮你提问。' : '先去「PPT 课件」导入一份课件，再回来提问。';
    setNote(errBox, msg, 'warn');
    toast(msg, 'error');
    return;
  }
  if (!question) {
    const msg = '还没输入问题，写下想弄懂的词句或概念，再点「提问」。';
    setNote(errBox, msg, 'warn');
    toast(msg, 'error');
    qEl.focus();
    return;
  }
  const scopeType = document.querySelector('input[name="ask-scope"]:checked').value;
  let pageScope = 'all';
  if (scopeType === 'pages') {
    pageScope = $('#ask-pages-input').value.trim();
    if (!pageScope) {
      const msg = '选了「指定页码」，请填上页码，例如 2 或 1,3 或 2-4。';
      setNote(errBox, msg, 'warn');
      toast(msg, 'error');
      $('#ask-pages-input').focus();
      return;
    }
  }
  const status = $('#ask-status');
  if (status) status.textContent = '小北正在课件里找原文…';
  const r = await withBusy($('#btn-ask'), '思考中…', () => call('ask_question', Number(id), pageScope, question));
  if (status) status.textContent = '';
  // 失败时保留输入内容，方便重试
  if (!r || !r.ok) {
    const raw = (r && r.message) || '小北暂时没能回答，请稍后再试';
    const isNet = /网络|超时|连接/.test(raw);
    setNote(errBox, isNet
      ? '网络没连上，你的问题还留在输入框里。检查网络后点「提问」再试一次。'
      : raw + '。你的问题还留在输入框里，可以稍后重试。', 'err');
    return;
  }
  state.currentAsk = {
    ppt_id: Number(id),
    page_scope: pageScope,
    question,
    answer: r.answer,
    covered: r.covered,
    source_pages: r.source_pages
  };
  const box = $('#ask-result');
  if (box) box.classList.remove('hidden');
  const badge = $('#ask-coverage-badge');
  if (badge) {
    badge.className = 'tag ' + (r.covered ? 'tag-ok' : 'tag-warn');
    badge.textContent = r.covered ? '课件已覆盖' : '课件未覆盖';
  }
  $('#ask-answer').textContent = r.answer || '';
  $('#ask-source-pages').textContent = (r.covered && r.source_pages && r.source_pages.length)
    ? ('来源页：第 ' + r.source_pages.join('、') + ' 页')
    : '课件未覆盖：用课件里的原词提问，或指定页码看看，小北不会编造课件内容。';
  $('#ask-scope-desc').textContent = r.scope_desc || '';
}

async function saveDoubt() {
  if (!state.currentAsk) return;
  const a = state.currentAsk;
  const r = await withBusy($('#btn-save-doubt'), '保存中…', () => call('save_doubt', a.ppt_id, a.page_scope, a.question, a.answer, (a.source_pages || []).join('、')));
  if (r && r.ok) await loadDoubts(state.doubtFilter);
}

async function openSettings() {
  const modal = $('#modal-settings');
  if (modal) modal.classList.remove('hidden');
  const c = await call('get_config');
  if (c && c.api_key !== undefined) {
    $('#cfg-api-key').value = c.api_key || '';
    $('#cfg-base-url').value = c.base_url || 'https://api.deepseek.com';
    $('#cfg-model').value = c.model || 'deepseek-chat';
  }
}

function closeSettings() {
  const modal = $('#modal-settings');
  if (modal) modal.classList.add('hidden');
}

async function saveSettings() {
  const cfg = {
    api_key: $('#cfg-api-key').value.trim(),
    base_url: $('#cfg-base-url').value.trim() || 'https://api.deepseek.com',
    model: $('#cfg-model').value.trim() || 'deepseek-chat'
  };
  const r = await withBusy($('#btn-save-settings'), '保存中…', () => call('save_config', cfg));
  if (r && r.ok) closeSettings();
}

async function clearData() {
  const first = confirm('确定清空全部课件、学习文档和疑惑本吗？此操作不可恢复，API 设置会保留。');
  if (!first) return;
  const second = confirm('再确认一次：真的要清空全部学习数据吗？');
  if (!second) return;
  const r = await withBusy($('#btn-clear-data'), '清空中…', () => call('clear_all_data'));
  if (!r || !r.ok) return;
  closeSettings();
  state.currentAsk = null;
  $('#ask-result').classList.add('hidden');
  setNote($('#ask-error'), '');
  await Promise.all([loadPpts(), loadDocs(), loadDoubts('')]);
  showView('view-ppts');
}

async function importPpt(btn) {
  const r = await withBusy(btn || $('#btn-import-ppt'), '读取中…', () => call('import_ppt_dialog'));
  if (r && r.ok) await loadPpts();
}

async function loadSample(btn) {
  const r = await withBusy(btn || $('#btn-load-sample'), '载入中…', () => call('load_sample_ppt'));
  if (r && r.ok) await loadPpts();
}

function detailToDoc() {
  if (!state.currentPpt) return;
  showView('view-docs');
  loadPpts().then(() => {
    const sel = $('#doc-ppt-select');
    if (sel) sel.value = String(state.currentPpt.id);
    loadDocs();
  });
}

function bind() {
  if (bound) return;
  bound = true;

  window.addEventListener('dragover', e => e.preventDefault());
  window.addEventListener('drop', e => e.preventDefault());

  $$('.nav-item').forEach(btn => {
    btn.addEventListener('click', () => {
      const target = btn.dataset.target;
      if (!target) return;
      showView(target);
      if (target === 'view-ppts') loadPpts();
      if (target === 'view-docs') loadPpts().then(loadDocs);
      if (target === 'view-ask') loadPpts();
      if (target === 'view-doubts') loadDoubts(state.doubtFilter);
    });
  });

  const openBtn = $('#btn-open-settings');
  if (openBtn) openBtn.addEventListener('click', openSettings);
  const closeBtn = $('#btn-close-settings');
  if (closeBtn) closeBtn.addEventListener('click', closeSettings);
  const saveBtn = $('#btn-save-settings');
  if (saveBtn) saveBtn.addEventListener('click', saveSettings);
  const clearBtn = $('#btn-clear-data');
  if (clearBtn) clearBtn.addEventListener('click', clearData);

  const wImport = $('#btn-welcome-import');
  if (wImport) wImport.addEventListener('click', () => importPpt(wImport));
  const wSample = $('#btn-welcome-sample');
  if (wSample) wSample.addEventListener('click', () => loadSample(wSample));
  const sampleBtn = $('#btn-load-sample');
  if (sampleBtn) sampleBtn.addEventListener('click', () => loadSample(sampleBtn));
  const importBtn = $('#btn-import-ppt');
  if (importBtn) importBtn.addEventListener('click', () => importPpt(importBtn));
  const backPpts = $('#btn-back-ppts');
  if (backPpts) backPpts.addEventListener('click', () => showView('view-ppts'));
  const toDoc = $('#btn-detail-to-doc');
  if (toDoc) toDoc.addEventListener('click', detailToDoc);

  const genBtn = $('#btn-generate-doc');
  if (genBtn) genBtn.addEventListener('click', generateDoc);
  const backDocs = $('#btn-back-docs');
  if (backDocs) backDocs.addEventListener('click', () => { showView('view-docs'); loadDocs(); });
  const copyBtn = $('#btn-copy-doc');
  if (copyBtn) copyBtn.addEventListener('click', copyDoc);

  const askSel = $('#ask-ppt-select');
  if (askSel) askSel.addEventListener('change', updateAskHint);
  $$('input[name="ask-scope"]').forEach(r => {
    r.addEventListener('change', () => {
      const isPages = document.querySelector('input[name="ask-scope"]:checked').value === 'pages';
      const input = $('#ask-pages-input');
      if (input) input.disabled = !isPages;
    });
  });
  const askBtn = $('#btn-ask');
  if (askBtn) askBtn.addEventListener('click', askQuestion);
  const saveDoubtBtn = $('#btn-save-doubt');
  if (saveDoubtBtn) saveDoubtBtn.addEventListener('click', saveDoubt);

  $$('#doubt-filters button').forEach(btn => {
    btn.addEventListener('click', () => {
      $$('#doubt-filters button').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      state.doubtFilter = btn.dataset.status || '';
      loadDoubts(state.doubtFilter);
    });
  });
}

function waitApi() {
  if (window.pywebview && window.pywebview.api) {
    if (!booted) {
      booted = true;
      Promise.all([loadPpts(), loadDocs(), loadDoubts(null, true)]).then(refreshWelcome);
    }
    return;
  }
  setTimeout(waitApi, 200);
}

function start() {
  bind();
  waitApi();
}

window.openPptDetail = openPptDetail;
window.deletePpt = deletePpt;
window.openDocDetail = openDocDetail;
window.deleteDoc = deleteDoc;
window.toggleDoubt = toggleDoubt;
window.deleteDoubt = deleteDoubt;

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', start);
} else {
  start();
}
