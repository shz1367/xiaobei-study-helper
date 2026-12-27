const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
const esc=s=>String(s??'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
let ppts=[],curP=null,curD=null,curA=null,filter='';

function toast(m,t=''){const d=document.createElement('div');d.className='toast '+t;d.textContent=m;$('#toast-container').appendChild(d);setTimeout(()=>d.remove(),2500);}
function view(id){$$('.view').forEach(v=>v.classList.remove('active'));const el=$('#'+id);if(el)el.classList.add('active');$$('.nav-item').forEach(b=>b.classList.toggle('active',b.dataset.target===id));}
async function api(fn,...a){if(!window.pywebview||!window.pywebview.api)return{ok:false,message:'桥接未就绪'};try{return await window.pywebview.api[fn](...a);}catch(e){return{ok:false,message:String(e)};}}

async function loadPpts(){
  const r=await api('list_ppts');if(!r.ok)return;
  ppts=r.items||[];
  $('#ppt-list').innerHTML=ppts.length?ppts.map(p=>`<div class="card"><div><div class="card-title">${esc(p.title)}</div><div class="card-meta">共 ${p.slide_count} 页 · ${esc(p.created_at)}</div><div style="margin-top:6px">${p.parse_status==='failed'?'<span class="badge badge-fail">未提取到文字，可能为图片版PPT</span>':'<span class="badge badge-ok">解析成功</span>'}</div></div><div class="card-actions"><button class="btn btn-secondary" onclick="openP(${p.id})">查看详情</button><button class="btn btn-danger" onclick="delP(${p.id})">删除</button></div></div>`).join(''):'<div class="empty">还没有导入课件。点击右上角“导入 PPT”或“载入示例课件”。</div>';
  const opt='<option value="">-- 请选择课件 --</option>'+ppts.map(p=>`<option value="${p.id}">${esc(p.title)}（${p.slide_count}页）</option>`).join('');
  ['#doc-ppt-select','#ask-ppt-select'].forEach(s=>{const el=$(s),v=el.value;el.innerHTML=opt;if(v)el.value=v;});
  hint();
}
function hint(){const p=ppts.find(x=>x.id===Number($('#ask-ppt-select').value||0));$('#ask-ppt-pages').textContent=p?`当前课件共 ${p.slide_count} 页`:'';}

async function openP(id){
  const r=await api('get_ppt',id);if(!r.ok)return toast(r.message,'error');
  const p=curP=r.item;
  $('#ppt-detail-title').textContent=p.title;
  $('#ppt-detail-meta').textContent=`共 ${p.slide_count} 页 · ${p.created_at}`;
  const al=$('#ppt-detail-alert');
  if(p.parse_status==='failed'){al.textContent='未提取到文字：这份课件可能是图片版PPT';al.classList.remove('hidden');}else al.classList.add('hidden');
  $('#ppt-slides').innerHTML=(p.slides||[]).length?p.slides.map(s=>`<div class="slide-card"><div class="slide-title">第 ${s.page} 页</div><div class="slide-text">${esc(s.text||'（本页无文字）')}</div></div>`).join(''):'<div class="empty">没有可显示的文字内容。</div>';
  view('view-ppt-detail');
}
async function delP(id){if(!confirm('确定删除这份课件吗？关联文档和疑惑也会删除。'))return;const r=await api('delete_ppt',id);if(r.ok){toast(r.message,'success');loadPpts();loadDocs();loadDoubts();}else toast(r.message,'error');}

async function loadDocs(){
  const r=await api('list_docs');if(!r.ok)return;
  const ds=r.items||[];
  $('#doc-list').innerHTML=ds.length?ds.map(d=>`<div class="card"><div><div class="card-title">${esc(d.title)}</div><div class="card-meta">关联课件：${esc(d.ppt_title||'未知')} · ${esc(d.created_at)}</div></div><div class="card-actions"><button class="btn btn-secondary" onclick="openDoc(${d.id})">查看详情</button><button class="btn btn-danger" onclick="delDoc(${d.id})">删除</button></div></div>`).join(''):'<div class="empty">还没有学习文档。选择课件后点击“生成学习文档”。</div>';
}
async function openDoc(id){
  const r=await api('get_doc',id);if(!r.ok)return toast(r.message,'error');
  const d=curD=r.item,c=d.content||{};let h='';
  if(c.summary)h+=`<div class="doc-section"><h3>课程概述</h3><div class="slide-text">${esc(c.summary)}</div></div>`;
  (c.sections||[]).forEach(s=>{const pg=(s.source_pages||[]).join('、');h+=`<div class="doc-section"><h3>${esc(s.heading||'章节')}</h3><ul>${(s.points||[]).map(p=>`<li>${esc(p)}</li>`).join('')}</ul>${pg?`<div class="source-line">来源页：第 ${esc(pg)} 页</div>`:''}</div>`;});
  if((c.review_questions||[]).length)h+=`<div class="doc-section"><h3>复习思考</h3><ul>${c.review_questions.map(q=>`<li>${esc(q)}</li>`).join('')}</ul></div>`;
  $('#doc-detail-title').textContent=d.title;
  $('#doc-detail-meta').textContent=`关联课件：${d.ppt_title||'未知'} · ${d.created_at}`;
  $('#doc-detail-body').innerHTML=h||'<div class="empty">文档内容为空。</div>';
  view('view-doc-detail');
}
async function delDoc(id){if(!confirm('确定删除这份学习文档吗？'))return;const r=await api('delete_doc',id);if(r.ok){toast(r.message,'success');loadDocs();}else toast(r.message,'error');}

async function loadDoubts(){
  const r=await api('list_doubts',filter||null);if(!r.ok)return;
  const qs=r.items||[];
  $('#doubt-list').innerHTML=qs.length?qs.map(q=>{const ok=q.status==='resolved';return `<div class="card" style="align-items:flex-start"><div style="flex:1"><div class="card-title">${esc(q.question)}</div><div class="card-meta">关联课件：${esc(q.ppt_title||'未知')} · 范围：${esc(q.page_scope||'整份')} · ${esc(q.created_at)}</div><div class="answer-box" style="font-size:13px">${esc(q.answer||'（暂无回答）')}</div>${q.source_pages?`<div class="source-line">来源页：${esc(q.source_pages)}</div>`:''}<div style="margin-top:6px"><span class="badge ${ok?'badge-ok':'badge-warn'}">${ok?'已解决':'未解决'}</span></div></div><div class="card-actions"><button class="btn btn-secondary" onclick="toggleDoubt(${q.id})">${ok?'恢复未解决':'标记已解决'}</button><button class="btn btn-danger" onclick="delDoubt(${q.id})">删除</button></div></div>`;}).join(''):'<div class="empty">疑惑本还是空的。</div>';
}
async function toggleDoubt(id){const r=await api('toggle_doubt',id);toast(r.message||'完成',r.ok?'success':'error');if(r.ok)loadDoubts();}
async function delDoubt(id){if(!confirm('确定删除这条疑惑吗？'))return;const r=await api('delete_doubt',id);toast(r.message||'完成',r.ok?'success':'error');if(r.ok)loadDoubts();}

function bind(){
  window.addEventListener('dragover',e=>e.preventDefault());
  window.addEventListener('drop',e=>e.preventDefault());

  $$('.nav-item').forEach(b=>b.onclick=()=>{
    const t=b.dataset.target;view(t);
    if(t==='view-ppts')loadPpts();
    if(t==='view-docs')loadPpts().then(loadDocs);
    if(t==='view-ask')loadPpts();
    if(t==='view-doubts')loadDoubts();
  });

  $('#btn-open-settings').onclick=async()=>{
    const c=await api('get_config');
    $('#cfg-api-key').value=(c&&c.api_key)||'';
    $('#cfg-base-url').value=(c&&c.base_url)||'https://api.deepseek.com';
    $('#cfg-model').value=(c&&c.model)||'deepseek-chat';
    $('#modal-settings').classList.remove('hidden');
  };
  $('#btn-close-settings').onclick=()=>$('#modal-settings').classList.add('hidden');
  $('#btn-save-settings').onclick=async()=>{
    await api('save_config',{api_key:$('#cfg-api-key').value.trim(),base_url:$('#cfg-base-url').value.trim()||'https://api.deepseek.com',model:$('#cfg-model').value.trim()||'deepseek-chat'});
    toast('设置已保存','success');$('#modal-settings').classList.add('hidden');
  };

  $('#btn-import-ppt').onclick=async()=>{const r=await api('import_ppt_dialog');if(r.cancelled)return;toast(r.message||'完成',r.ok?(r.status==='failed'?'error':'success'):'error');if(r.ok)loadPpts();};
  $('#btn-load-sample').onclick=async()=>{const r=await api('load_sample_ppt');toast(r.message||'完成','success');if(r.ok)loadPpts();};
  $('#btn-back-ppts').onclick=()=>view('view-ppts');
  $('#btn-detail-to-doc').onclick=()=>{if(!curP)return;view('view-docs');loadPpts().then(()=>{$('#doc-ppt-select').value=String(curP.id);loadDocs();});};
  $('#btn-generate-doc').onclick=async()=>{
    const id=$('#doc-ppt-select').value;if(!id)return toast('请先选择课件','error');
    const b=$('#btn-generate-doc');b.disabled=true;$('#doc-gen-status').textContent='AI 生成中...';
    const r=await api('generate_doc',Number(id));b.disabled=false;$('#doc-gen-status').textContent='';
    if(!r.ok)return toast(r.message,'error');
    toast('生成成功','success');await loadDocs();openDoc(r.doc_id);
  };
  $('#btn-back-docs').onclick=()=>{view('view-docs');loadDocs();};
  $('#btn-copy-doc').onclick=async()=>{
    if(!curD)return;const c=curD.content||{};let a=[curD.title||'学习文档',''];
    if(c.summary)a.push('概述：',c.summary,'');
    (c.sections||[]).forEach(s=>{a.push('【'+(s.heading||'')+'】');(s.points||[]).forEach(p=>a.push('- '+p));if((s.source_pages||[]).length)a.push('来源页：第 '+s.source_pages.join('、')+' 页');a.push('');});
    const r=await api('copy_text',a.join('\n'));toast(r.message||'已复制',r.ok?'success':'error');
  };

  $('#ask-ppt-select').onchange=hint;
  $$('input[name="ask-scope"]').forEach(r=>r.onchange=()=>{$('#ask-pages-input').disabled=document.querySelector('input[name="ask-scope"]:checked').value!=='pages';});
  $('#btn-ask').onclick=async()=>{
    const id=$('#ask-ppt-select').value,q=$('#ask-question').value.trim();
    if(!id)return toast('请选择课件','error');if(!q)return toast('请输入问题','error');
    const sc=$('input[name="ask-scope"]:checked').value;let scope='all';
    if(sc==='pages'){scope=$('#ask-pages-input').value.trim();if(!scope)return toast('请输入页码','error');}
    const b=$('#btn-ask');b.disabled=true;$('#ask-status').textContent='AI 作答中...';
    const r=await api('ask_question',Number(id),scope,q);b.disabled=false;$('#ask-status').textContent='';
    if(!r.ok)return toast(r.message,'error');
    curA={ppt_id:Number(id),page_scope:scope,question:q,answer:r.answer,covered:r.covered,source_pages:r.source_pages};
    $('#ask-result').classList.remove('hidden');
    $('#ask-coverage-badge').className='badge '+(r.covered?'badge-ok':'badge-warn');
    $('#ask-coverage-badge').textContent=r.covered?'课件已覆盖':'课件未覆盖';
    $('#ask-answer').textContent=r.answer||'';
    $('#ask-source-pages').textContent=(r.covered&&r.source_pages&&r.source_pages.length)?('来源页：第 '+r.source_pages.join('、')+' 页'):'未覆盖提示：当前课件所选页面未找到直接相关内容。';
  };
  $('#btn-save-doubt').onclick=async()=>{if(!curA)return;const r=await api('save_doubt',curA.ppt_id,curA.page_scope,curA.question,curA.answer,(curA.source_pages||[]).join('、'));toast(r.message||'已保存','success');};

  $$('#doubt-filters button').forEach(b=>b.onclick=