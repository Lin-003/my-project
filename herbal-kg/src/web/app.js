const state = { view: 'overview', overview: null, herbs: [], conflicts: [] };
const app = document.querySelector('#app');
const pageTitle = document.querySelector('#page-title');
const titles = { overview: '知识总览', herbs: '药材检索', conflicts: '冲突审阅', quality: '数据质量' };
const esc = (value = '') => String(value).replace(/[&<>"']/g, char => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#039;' }[char]));
const displayValue = value => typeof value === 'string' ? value : JSON.stringify(value, null, 2);
const configuredAPIBase = document.querySelector('meta[name="api-base"]')?.content.trim();
const API_BASE = configuredAPIBase || (location.port === '8765' || location.protocol === 'file:' ? 'http://127.0.0.1:8000' : '');
const apiURL = path => `${API_BASE}${path}`;
const setConnectionStatus = connected => { const status = document.querySelector('#connection-status'); if (!status) return; status.classList.toggle('connected', connected); status.classList.toggle('offline', !connected); status.lastChild.textContent = connected ? '本地数据已连接' : '数据服务未连接'; };
const fetchJSON = async path => {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 10000);
  try {
    const response = await fetch(apiURL(path), { signal: controller.signal });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || `接口请求失败（${response.status}）`);
    setConnectionStatus(true);
    return payload;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('接口响应超时，请确认后端服务已启动');
    setConnectionStatus(false);
    if (error instanceof TypeError) throw new Error(`无法连接数据服务（${API_BASE || '当前页面'}）`);
    throw error;
  } finally { clearTimeout(timeout); }
};
const showToast = message => { const toast = document.querySelector('#toast'); toast.textContent = message; toast.classList.add('show'); setTimeout(() => toast.classList.remove('show'), 2200); };
const formatNumber = value => Number(value || 0).toLocaleString('zh-CN');
const loading = label => { app.innerHTML = `<section class="state-panel"><span class="spinner"></span><h3>正在加载${label}</h3><p>正在读取本地研究数据，请稍候。</p></section>`; };

async function renderOverview() {
  if (!state.overview) loading('知识总览');
  state.overview = state.overview || await fetchJSON('/api/overview');
  const data = state.overview;
  document.querySelector('#pending-badge').textContent = data.metrics.pending_conflicts;
  const maxCategory = Math.max(...data.category_distribution.map(item => item.count), 1);
  app.innerHTML = `<section class="hero-panel"><div><p class="eyebrow">版本 · 本地研究数据集 01</p><h2>让古籍里的每一味药，<br>都能被检索、验证与追溯。</h2><p>结构化药材 · 实体标注 · 知识冲突，共同构成研究工作流。</p><button class="hero-action" data-go="herbs">开始检索 <span>→</span></button></div><div class="hero-date">数据同步<strong>${new Date().toLocaleDateString('zh-CN')}</strong><small>数据集状态正常</small></div></section>
  <section class="metric-grid">${[['收录药材',data.metrics.herbs,'种'],['实体提及',data.metrics.entity_mentions,'条'],['待审冲突',data.metrics.pending_conflicts,'项'],['归属分类',data.metrics.categories,'类']].map(([label,value,note]) => `<div class="metric"><div class="metric-label">${label}</div><div class="metric-value">${formatNumber(value)}</div><div class="metric-note">${note} · 本地数据</div></div>`).join('')}</section>
  <div class="section-grid"><section class="panel"><div class="panel-heading"><h3>药材分类分布</h3><button class="link-button" data-go="herbs">查看全部 →</button></div>${data.category_distribution.map(item => `<div class="bar-row"><span>${esc(item.name.replace(/部第.+/, ''))}</span><div class="bar"><i style="width:${item.count / maxCategory * 100}%"></i></div><strong>${item.count}</strong></div>`).join('')}</section><section class="panel"><div class="panel-heading"><h3>冲突审阅队列</h3><button class="link-button" data-go="conflicts">进入审阅 →</button></div><div class="conflict-list">${data.recent_conflicts.map(item => `<div class="conflict-row"><div><div class="conflict-name">${esc(item.subject)}</div><div class="conflict-meta">${esc(item.values.join(' · '))}</div></div><span class="tag">${item.category === 'real_conflict' ? '重点冲突' : '待确认'}</span></div>`).join('')}</div></section></div>`;
}

async function renderHerbs(query = '') {
  loading('药材');
  const data = await fetchJSON(`/api/herbs?q=${encodeURIComponent(query)}&limit=100`); state.herbs = data.items;
  app.innerHTML = `<div class="view-intro"><div><p class="eyebrow">知识库</p><h2>药材检索</h2><p>检索药材全部原文属性，并查看附方、炮制及药材提及。</p></div><span class="result-count">${data.total}<small>条记录</small></span></div><div class="toolbar"><div class="input-wrap"><span>⌕</span><input class="input" id="herb-query" value="${esc(query)}" placeholder="输入药材名、属性内容或章节"/></div><button class="primary-button" id="herb-search">检索</button><span class="metric-label">支持回车快速检索</span></div>${data.items.length ? `<div class="table-wrap"><table class="data-table herb-table"><thead><tr><th>药材</th><th>分类</th><th>性味</th><th>主治摘要</th><th>炮制 / 修治</th><th>附方</th><th>章节</th><th></th></tr></thead><tbody>${data.items.map(item => `<tr data-herb="${esc(item.name)}"><td class="herb-name-cell"><span class="name-cell">${esc(item.name)}</span><span class="sub-cell">${esc(item.source)}</span></td><td data-label="分类"><span class="category-pill">${esc(item.category)}</span></td><td data-label="性味"><div class="field-stack"><span class="field-label">性味</span><span class="field-value field-value-truncate">${esc(item.property)}</span></div></td><td data-label="主治"><div class="field-stack field-stack-long"><span class="field-label">主治</span><span class="field-value field-value-truncate">${esc(item.indication)}</span></div></td><td data-label="炮制 / 修治"><span class="search-excerpt">${esc(item.preparation || '未载')}</span></td><td data-label="附方"><span class="search-excerpt">${esc(item.formulas || '未载')}</span></td><td data-label="章节"><div class="section-badge">${item.sections}</div></td><td class="row-arrow">→</td></tr>`).join('')}</tbody></table></div>` : `<section class="state-panel"><span class="state-icon">⌕</span><h3>没有找到匹配药材</h3><p>试试更短的关键词，或搜索药材的其他属性。</p></section>`}`;
  document.querySelector('#herb-search').onclick = () => renderHerbs(document.querySelector('#herb-query').value);
  document.querySelector('#herb-query').onkeydown = event => { if (event.key === 'Enter') renderHerbs(event.target.value); };
  document.querySelectorAll('[data-herb]').forEach(row => row.onclick = () => openHerb(row.dataset.herb));
}

async function openHerb(name) {
  const item = await fetchJSON(`/api/herbs/${encodeURIComponent(name)}`);
  const sections = Object.entries(item).filter(([key, value]) => !['name','category','source','_relations','_illustrations'].includes(key) && value);
  const relations = item._relations || [];
  const illustrations = item._illustrations || [];
  document.querySelector('#drawer-root').innerHTML = `<div class="drawer-backdrop" data-close></div><aside class="drawer"><button class="drawer-close" data-close>×</button><div class="drawer-label">${esc(item.category)}</div><h2>${esc(item.name)}</h2><p class="metric-label">文献来源：${esc(item.source || '未详')}</p><section class="detail-section"><h4>古籍原刻插图</h4><p class="relation-note">仅显示人工确认的原书图版区域，不使用外部图片。</p><div class="illustration-gallery">${illustrations.map((image, index) => `<figure class="illustration-item"><canvas class="illustration-crop" data-image="${esc(apiURL(image.image_url))}" data-bbox="${esc(JSON.stringify(image.bbox))}" aria-label="${esc(item.name)}的古籍原刻插图"></canvas><figcaption>原刻图版 · 第 ${image.page} 页<small>${esc(image.source_pdf)}${image.note ? ` · ${esc(image.note)}` : ''}</small></figcaption><button class="link-button illustration-remove" data-remove-illustration="${index}">移除此关联</button></figure>`).join('') || '<p class="illustration-empty">尚未核验到对应插图</p>'}</div><div class="illustration-editor"><h5>关联原书插图</h5><div class="illustration-controls"><select class="select" id="illustration-volume"><option value="vol1">第一册（卷 1–25）</option><option value="vol2">第二册（卷 26–52）</option></select><input class="input" id="illustration-page" type="number" min="1" max="1179" value="31" aria-label="古籍 PDF 页码"><button class="link-button" id="illustration-prev" aria-label="上一页">上一页</button><button class="link-button" id="illustration-next" aria-label="下一页">下一页</button><button class="link-button" id="illustration-preview">载入原页</button></div><div class="illustration-preview-stage" id="illustration-stage" hidden><img id="illustration-source" alt="原书扫描页，拖动选择药材插图区域"><div class="illustration-selection" id="illustration-selection" hidden></div></div><p class="relation-note">在原图页上拖动框选药材图像区域，确认题签后保存。</p><input class="input" id="illustration-note" placeholder="可记录图版题签或核验说明"><button class="primary-button" id="illustration-save">确认并关联此插图</button></div></section>${relations.length ? `<section class="detail-section relation-section"><h4>原文提及 · ${relations.length} 味已收录药材</h4><p class="relation-note">以下为文本提及关系，不代表已验证的配伍或药理关系。</p><div class="relation-list">${relations.map(relation => `<button class="relation-link" data-related="${esc(relation.name)}"><strong>${esc(relation.name)}</strong><span>${esc(relation.sections.join('、'))}</span></button>`).join('')}</div></section>` : ''}${sections.map(([key,value]) => `<div class="detail-section"><h4>${esc(key)}</h4><p>${esc(displayValue(value))}</p></div>`).join('')}</aside>`;

  const verification = document.createElement('label');
  verification.className = 'illustration-verify';
  verification.innerHTML = '<input id="illustration-verified" type="checkbox"> 我已核对图版题签与药材名称一致';
  document.querySelector('.illustration-editor').insertBefore(verification, document.querySelector('#illustration-note'));
  document.querySelectorAll('[data-close]').forEach(element => element.onclick = () => document.querySelector('#drawer-root').innerHTML = '');
  document.querySelectorAll('[data-related]').forEach(element => element.onclick = () => openHerb(element.dataset.related));
  document.querySelectorAll('[data-remove-illustration]').forEach(button => button.onclick = async () => {
    const response = await fetch(apiURL(`/api/herbs/${encodeURIComponent(name)}/illustrations/${button.dataset.removeIllustration}`), { method: 'DELETE' });
    if (!response.ok) { showToast('移除插图关联失败'); return; }
    await openHerb(name);
  });
  document.querySelectorAll('.illustration-crop').forEach(canvas => {
    const image = new Image();
    image.onload = () => {
      const [x, y, width, height] = JSON.parse(canvas.dataset.bbox);
      canvas.width = Math.max(1, Math.round(image.naturalWidth * width / 10000));
      canvas.height = Math.max(1, Math.round(image.naturalHeight * height / 10000));
      canvas.getContext('2d').drawImage(image, image.naturalWidth * x / 10000, image.naturalHeight * y / 10000, canvas.width, canvas.height, 0, 0, canvas.width, canvas.height);
    };
    image.src = canvas.dataset.image;
  });

  const volume = document.querySelector('#illustration-volume');
  const pageInput = document.querySelector('#illustration-page');
  const stage = document.querySelector('#illustration-stage');
  const source = document.querySelector('#illustration-source');
  const selection = document.querySelector('#illustration-selection');
  pageInput.max = volume.value === 'vol1' ? '1179' : '873';
  volume.onchange = () => { pageInput.max = volume.value === 'vol1' ? '1179' : '873'; pageInput.value = '1'; };
  const browsePage = offset => {
    const last = Number(pageInput.max);
    pageInput.value = String(Math.max(1, Math.min(last, Number(pageInput.value || 1) + offset)));
  };
  document.querySelector('#illustration-prev').onclick = () => browsePage(-1);
  document.querySelector('#illustration-next').onclick = () => browsePage(1);
  let selectedBox = null;
  let dragStart = null;
  const updateSelection = (left, top, right, bottom) => {
    const x = Math.min(left, right), y = Math.min(top, bottom);
    const width = Math.abs(right - left), height = Math.abs(bottom - top);
    selection.style.left = `${x}%`;
    selection.style.top = `${y}%`;
    selection.style.width = `${width}%`;
    selection.style.height = `${height}%`;
    selectedBox = [x, y, width, height].map(value => Math.round(value * 100));
  };
  document.querySelector('#illustration-preview').onclick = () => {
    const page = Number(pageInput.value);
    if (!Number.isInteger(page) || page < 1) { showToast('请输入有效的 PDF 页码'); return; }
    stage.hidden = false;
    selection.hidden = true;
    selectedBox = null;
    source.src = apiURL(`/api/illustrations/${volume.value}/${page}`);
    source.onerror = () => showToast('无法读取该册页图，请核对页码');
  };
  source.onpointerdown = event => {
    if (!source.naturalWidth) return;
    const rect = source.getBoundingClientRect();
    dragStart = { x: (event.clientX - rect.left) / rect.width * 100, y: (event.clientY - rect.top) / rect.height * 100 };
    source.setPointerCapture(event.pointerId);
    selection.hidden = false;
    updateSelection(dragStart.x, dragStart.y, dragStart.x, dragStart.y);
  };
  source.onpointermove = event => {
    if (!dragStart) return;
    const rect = source.getBoundingClientRect();
    const x = Math.max(0, Math.min(100, (event.clientX - rect.left) / rect.width * 100));
    const y = Math.max(0, Math.min(100, (event.clientY - rect.top) / rect.height * 100));
    updateSelection(dragStart.x, dragStart.y, x, y);
  };
  source.onpointerup = () => { dragStart = null; };
  document.querySelector('#illustration-save').onclick = async event => {
    if (!selectedBox || selectedBox[2] < 50 || selectedBox[3] < 50) { showToast('请先在原图上拖动框选插图区域'); return; }
    if (!document.querySelector('#illustration-verified').checked) { showToast('请先核对图版题签与药材名称'); return; }
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const response = await fetch(apiURL(`/api/herbs/${encodeURIComponent(name)}/illustrations`), {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ volume: volume.value, page: Number(pageInput.value), bbox: selectedBox, verified: document.querySelector('#illustration-verified').checked, note: document.querySelector('#illustration-note').value })
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || '保存图片关联失败');
      await openHerb(name);
      showToast('原刻插图已关联');
    } catch (error) { showToast(error.message); button.disabled = false; }
  };
}

async function renderConflicts() { loading('冲突队列'); const data = await fetchJSON('/api/conflicts'); state.conflicts = data.items; const pending = data.pending ?? data.items.filter(item => item.status === 'PENDING_MANUAL_REVIEW').length; document.querySelector('#pending-badge').textContent = pending; app.innerHTML = `<div class="view-intro"><div><p class="eyebrow">质量控制</p><h2>冲突审阅</h2><p>逐项核对候选属性，保留可追溯的研究决策。</p></div><span class="result-count accent">${pending}<small>项待处理</small></span></div><div class="toolbar"><select class="select" id="conflict-status"><option value="">全部状态</option><option value="PENDING_MANUAL_REVIEW">待人工审阅</option><option value="RESOLVED">已解决</option><option value="DISMISSED">已驳回</option></select><input class="input" id="conflict-query" placeholder="筛选药材名"/><span class="metric-label">输入后稍候自动筛选</span></div><div class="table-wrap"><table class="data-table"><thead><tr><th>药材</th><th>候选属性值</th><th>冲突类型</th><th>状态</th><th>操作</th></tr></thead><tbody id="conflict-body">${conflictRows(data.items)}</tbody></table></div>`; let filterTimer; let filterVersion = 0; const filter = async () => { clearTimeout(filterTimer); filterTimer = setTimeout(async () => { const version = ++filterVersion; const status = document.querySelector('#conflict-status').value; const q = document.querySelector('#conflict-query').value; try { const filtered = await fetchJSON(`/api/conflicts?status=${status}&q=${encodeURIComponent(q)}`); if (version !== filterVersion) return; state.conflicts = filtered.items; document.querySelector('#conflict-body').innerHTML = conflictRows(filtered.items); bindConflictRows(); } catch (error) { showToast(error.message); } }, 220); }; document.querySelector('#conflict-status').onchange = filter; document.querySelector('#conflict-query').oninput = filter; bindConflictRows(); }
const conflictRows = items => items.map(item => `<tr data-conflict="${esc(item.subject)}"><td><span class="name-cell">${esc(item.subject)}</span><span class="sub-cell">${esc(item.attribute)}</span></td><td>${item.values.map(value => `<div>${esc(value)}</div>`).join('')}</td><td><span class="tag">${item.category === 'real_conflict' ? '真实冲突' : '需研判'}</span></td><td><span class="tag ${item.status === 'RESOLVED' ? 'green' : ''}">${item.status === 'PENDING_MANUAL_REVIEW' ? '待审阅' : item.status === 'RESOLVED' ? '已解决' : '已驳回'}</span></td><td><button class="link-button">${item.status === 'PENDING_MANUAL_REVIEW' ? '审阅 →' : '查看 →'}</button></td></tr>`).join('') || '<tr><td colspan="5">暂无匹配记录</td></tr>';
function bindConflictRows() { document.querySelectorAll('[data-conflict]').forEach(row => row.onclick = () => openConflict(row.dataset.conflict)); }
async function openConflict(subject) { const item = state.conflicts.find(row => row.subject === subject) || (await fetchJSON(`/api/conflicts?q=${encodeURIComponent(subject)}`)).items[0]; if (!item) { showToast('未找到该冲突记录'); return; } document.querySelector('#drawer-root').innerHTML = `<div class="drawer-backdrop" data-close></div><aside class="drawer"><button class="drawer-close" data-close>×</button><div class="drawer-label">冲突审阅 · ${esc(item.attribute)}</div><h2>${esc(item.subject)}</h2><p class="metric-label">${esc(item.reason)}</p><div class="detail-section"><h4>候选值</h4>${item.values.map(value => `<p>${esc(value)}</p>`).join('')}</div><div class="detail-section"><h4>审阅决策</h4><div class="decision-form"><select class="select" id="decision-status"><option value="PENDING_MANUAL_REVIEW">待人工审阅</option><option value="RESOLVED">确认并解决</option><option value="DISMISSED">判定为非冲突</option></select><input class="input" id="final-value" placeholder="最终保留值（可选）" value="${esc(item.final_value)}"/><textarea class="input" id="decision-note" placeholder="记录依据或备注">${esc(item.note)}</textarea><button class="primary-button" id="save-decision">保存决策</button></div></div></aside>`; document.querySelector('#decision-status').value = item.status; document.querySelector('#save-decision').onclick = async () => { const button = document.querySelector('#save-decision'); button.disabled = true; try { const response = await fetch(apiURL(`/api/conflicts/${encodeURIComponent(subject)}/decision`), { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({ status:document.querySelector('#decision-status').value, final_value:document.querySelector('#final-value').value, note:document.querySelector('#decision-note').value }) }); const payload = await response.json().catch(() => ({})); if (!response.ok) throw new Error(payload.detail || '保存决策失败'); const updated = state.conflicts.find(row => row.subject === subject); if (updated) Object.assign(updated, payload.decision); document.querySelector('#drawer-root').innerHTML = ''; state.overview = null; showToast('审阅决策已保存'); renderConflicts(); } catch (error) { showToast(error.message); button.disabled = false; } }; document.querySelectorAll('[data-close]').forEach(element => element.onclick = () => document.querySelector('#drawer-root').innerHTML = ''); }

async function renderQuality() { loading('数据质量'); const data = await fetchJSON('/api/quality'); const counts = Object.entries(data.entity_counts).sort((a,b) => b[1] - a[1]); app.innerHTML = `<div class="view-intro"><div><p class="eyebrow">数据健康度</p><h2>数据质量</h2><p>检查标注完整性与实体抽取结果，及时发现需要清洗的记录。</p></div><span class="quality-mark">✓<small>本地检查</small></span></div><div class="quality-grid"><div class="quality-card"><span class="card-kicker">BIO</span><h3>BIO 标注条目</h3><div class="quality-number">${formatNumber(data.bio_records)}</div><div class="quality-ok">${data.bio_invalid_sequences ? '发现序列长度问题' : '标签序列长度一致'}</div></div><div class="quality-card"><span class="card-kicker">NER</span><h3>预标注任务</h3><div class="quality-number">${formatNumber(data.prelabeled_records)}</div><div class="quality-ok">实体抽取结果已载入</div></div><div class="quality-card"><span class="card-kicker">TXT</span><h3>空文本记录</h3><div class="quality-number">${formatNumber(data.empty_text_records)}</div><div class="quality-ok">${data.empty_text_records ? '建议清洗' : '文本完整'}</div></div></div><section class="panel quality-panel"><div class="panel-heading"><h3>实体类型分布</h3><span class="metric-label">${formatNumber(Object.values(data.entity_counts).reduce((a,b)=>a+b,0))} 条提及</span></div>${counts.map(([name,count]) => `<div class="bar-row"><span>${esc(name)}</span><div class="bar"><i style="width:${count / Math.max(counts[0]?.[1] || 1,1) * 100}%"></i></div><strong>${formatNumber(count)}</strong></div>`).join('')}</section>`; }
async function render() { pageTitle.textContent = titles[state.view]; try { if (state.view === 'overview') await renderOverview(); if (state.view === 'herbs') await renderHerbs(); if (state.view === 'conflicts') await renderConflicts(); if (state.view === 'quality') await renderQuality(); } catch (error) { app.innerHTML = `<section class="state-panel error-panel"><span class="state-icon">!</span><h3>数据服务暂不可用</h3><p>${esc(error.message)}</p><button class="primary-button" data-retry>重新连接</button></section>`; } }
document.addEventListener('click', event => { if (event.target.closest('[data-retry]')) render(); });
document.querySelectorAll('.nav-item').forEach(button => button.onclick = () => { state.view = button.dataset.view; document.querySelectorAll('.nav-item').forEach(item => item.classList.toggle('active', item === button)); render(); });
document.addEventListener('click', event => { const button = event.target.closest('[data-go]'); if (!button) return; state.view = button.dataset.go; document.querySelector(`[data-view="${state.view}"]`).click(); });
document.querySelector('#global-search').onkeydown = event => {
  if (event.key !== 'Enter') return;
  const query = event.target.value.trim();
  state.view = 'herbs';
  const herbTab = document.querySelector('[data-view="herbs"]');
  if (herbTab) {
    document.querySelectorAll('.nav-item').forEach(item => item.classList.toggle('active', item === herbTab));
    herbTab.classList.add('active');
  }
  renderHerbs(query);
};
document.addEventListener('keydown', event => { if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); document.querySelector('#global-search').focus(); } });
const sidebarResizer = document.querySelector('#sidebar-resizer');
const sidebarWidthKey = 'bencao-sidebar-width';
const sidebarWidthMin = 208;
const sidebarWidthDefault = 258;
const sidebarWidthMax = () => Math.min(440, window.innerWidth - 360);
const setSidebarWidth = width => {
  const maxWidth = sidebarWidthMax();
  const bounded = Math.min(maxWidth, Math.max(sidebarWidthMin, width));
  document.documentElement.style.setProperty('--sidebar-width', `${bounded}px`);
  sidebarResizer.setAttribute('aria-valuenow', String(bounded));
  sidebarResizer.setAttribute('aria-valuemax', String(maxWidth));
  return bounded;
};
try {
  const savedWidth = Number(localStorage.getItem(sidebarWidthKey));
  setSidebarWidth(Number.isFinite(savedWidth) && savedWidth ? savedWidth : sidebarWidthDefault);
} catch {
  setSidebarWidth(sidebarWidthDefault);
}
sidebarResizer.addEventListener('pointerdown', event => {
  if (event.button !== 0) return;
  sidebarResizer.setPointerCapture(event.pointerId);
  document.body.classList.add('resizing-sidebar');
});
sidebarResizer.addEventListener('pointermove', event => {
  if (!sidebarResizer.hasPointerCapture(event.pointerId)) return;
  setSidebarWidth(event.clientX);
});
const finishSidebarResize = () => {
  document.body.classList.remove('resizing-sidebar');
  try { localStorage.setItem(sidebarWidthKey, sidebarResizer.getAttribute('aria-valuenow')); } catch {}
};
sidebarResizer.addEventListener('pointerup', finishSidebarResize);
sidebarResizer.addEventListener('pointercancel', finishSidebarResize);
sidebarResizer.addEventListener('keydown', event => {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  const current = Number(sidebarResizer.getAttribute('aria-valuenow'));
  const step = event.shiftKey ? 32 : 16;
  const next = event.key === 'Home' ? sidebarWidthDefault
    : event.key === 'End' ? sidebarWidthMax()
      : current + (event.key === 'ArrowRight' ? step : -step);
  const bounded = setSidebarWidth(next);
  try { localStorage.setItem(sidebarWidthKey, String(bounded)); } catch {}
});
window.addEventListener('resize', () => setSidebarWidth(Number(sidebarResizer.getAttribute('aria-valuenow'))));
render();
