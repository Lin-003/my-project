(function () {
  'use strict';
  window.Bencao = window.Bencao || {};
  var app = {};
  var view = document.getElementById('view');

  var LS = {
    favorites: 'bencao:favorites',
    notes: 'bencao:notes',
    history: 'bencao:history'
  };

  var BENS = ['草部', '水部', '火部', '土部', '金石部', '石部', '谷部', '菜部', '果部', '木部', '服器部', '虫部', '鳞部', '介部', '禽部', '兽部', '人部'];

  var SECTION_TITLES = {
    property_completion: '属性补全'
  };

  var currentHerb = null;
  var currentHerbCategory = '';

  function esc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function stateHTML(kind, message) {
    var inner = kind === 'loading' ? '<i class="spinner" aria-hidden="true"></i>' : '';
    inner += '<span>' + esc(message) + '</span>';
    if (kind === 'error') inner += '<button class="retry-btn" data-retry>重试</button>';
    return '<div class="view-state ' + kind + '">' + inner + '</div>';
  }

  function safeDecode(s) {
    try { return decodeURIComponent(s); } catch (err) { return s; }
  }

  function parseRoute() {
    var raw = (location.hash || '#/home').replace(/^#/, '');
    var qIndex = raw.indexOf('?');
    var path = qIndex >= 0 ? raw.slice(0, qIndex) : raw;
    var query = new URLSearchParams(qIndex >= 0 ? raw.slice(qIndex + 1) : '');
    var seg = path.split('/').filter(Boolean);
    if (!seg.length) seg = ['home'];
    return { seg: seg, query: query };
  }

  function updateNav(seg0) {
    document.querySelectorAll('.nav-link').forEach(function (a) {
      if (a.dataset.route === seg0) a.setAttribute('aria-current', 'page');
      else a.removeAttribute('aria-current');
    });
  }

  /* ---------- 本地存储 ---------- */

  function readLS(key, fallback) {
    var raw = localStorage.getItem(key);
    if (raw == null) return fallback;
    return JSON.parse(raw);
  }

  function writeLS(key, value) {
    localStorage.setItem(key, JSON.stringify(value));
  }

  function favs() {
    try { return readLS(LS.favorites, []); } catch (err) { return []; }
  }

  function notes() {
    try { return readLS(LS.notes, []); } catch (err) { return []; }
  }

  function hist() {
    try { return readLS(LS.history, []); } catch (err) { return []; }
  }

  function isFav(name) {
    return favs().some(function (f) { return f.name === name; });
  }

  function toggleFav(name, category) {
    var list = favs();
    var idx = list.findIndex(function (f) { return f.name === name; });
    var fav;
    if (idx >= 0) {
      list.splice(idx, 1);
      fav = false;
    } else {
      list.unshift({ name: name, category: category || '', time: Date.now() });
      fav = true;
    }
    writeLS(LS.favorites, list);
    return fav;
  }

  function removeFav(name) {
    writeLS(LS.favorites, favs().filter(function (f) { return f.name !== name; }));
  }

  function findNote(name) {
    return notes().find(function (n) { return n.name === name; }) || null;
  }

  function saveNote(name, text) {
    var t = (text || '').trim();
    if (!t) {
      deleteNote(name);
      return;
    }
    var list = notes();
    var idx = list.findIndex(function (n) { return n.name === name; });
    if (idx >= 0) {
      list[idx].text = t;
      list[idx].time = Date.now();
    } else {
      list.unshift({ name: name, text: t, time: Date.now() });
    }
    writeLS(LS.notes, list);
  }

  function deleteNote(name) {
    writeLS(LS.notes, notes().filter(function (n) { return n.name !== name; }));
  }

  function pushHistory(name) {
    var list = hist().filter(function (h) { return h !== name; });
    list.unshift(name);
    writeLS(LS.history, list.slice(0, 50));
  }

  function removeHistory(name) {
    writeLS(LS.history, hist().filter(function (h) { return h !== name; }));
  }

  /* ---------- 通用渲染 ---------- */

  function highlight(text, matches) {
    var sorted = (matches || []).slice().sort(function (a, b) { return a[0] - b[0]; });
    if (!sorted.length) return esc(text);
    var out = '';
    var pos = 0;
    sorted.forEach(function (m) {
      var s = m[0];
      var e = m[1];
      if (s < pos || e <= s) return;
      out += esc(text.slice(pos, s)) + '<mark>' + esc(text.slice(s, e)) + '</mark>';
      pos = e;
    });
    out += esc(text.slice(pos));
    return out;
  }

  function sectionHTML(s) {
    var title = s.title || SECTION_TITLES[s.key] || s.key;
    return '<section class="section"><h3 class="section-title">' + esc(title) + '</h3>' +
      '<div class="section-text">' + esc(s.text) + '</div></section>';
  }

  function quoteHTML(q) {
    return '<blockquote class="quote"><p class="quote-text">' + highlight(q.text || '', q.matches || []) + '</p>' +
      '<footer class="quote-meta">第 ' + esc(q.line) + ' 行 · ' + esc(q.chapter || '') + '</footer></blockquote>';
  }

  /* ---------- 首页 ---------- */

  async function renderHome() {
    view.innerHTML = '<div class="page page-home">' + stateHTML('loading', '正在加载首页数据') + '</div>';
    var box = view.firstElementChild;
    var data;
    try {
      data = await window.Bencao.api.overview();
    } catch (err) {
      box.innerHTML = stateHTML('error', err.message);
      return;
    }
    var isEmpty = !(data.bens || []).length && !(data.featured || []).length && !(data.starter_questions || []).length;
    if (isEmpty) {
      box.innerHTML = stateHTML('empty', '首页数据为空');
      return;
    }
    var m = data.metrics || {};
    var maxBen = 1;
    (data.bens || []).forEach(function (b) { if (b.count > maxBen) maxBen = b.count; });

    var bensHTML = (data.bens || []).map(function (b) {
      var w = Math.max(4, Math.round((b.count / maxBen) * 100));
      return '<li class="ben-item"><span class="ben-name">' + esc(b.name) + '</span>' +
        '<span class="ben-bar"><i style="width:' + w + '%"></i></span>' +
        '<span class="ben-count">' + esc(b.count) + '</span></li>';
    }).join('');

    var metricDefs = [
      ['药材', m.herbs], ['部', m.bens], ['部类', m.categories],
      ['附方', m.formulas], ['图谱关系', m.relations], ['原文字符', m.text_chars]
    ];
    var metricsHTML = metricDefs.map(function (d) {
      var v = d[1] == null ? '—' : Number(d[1]).toLocaleString('zh-CN');
      return '<div class="metric-card"><b>' + v + '</b><span>' + d[0] + '</span></div>';
    }).join('');

    var featuredHTML = (data.featured || []).map(function (f) {
      return '<button class="featured-card" data-name="' + esc(f.name) + '">' +
        '<strong>' + esc(f.name) + '</strong><span class="muted">' + esc(f.category || '') + '</span>' +
        '<p>' + esc(f.excerpt || '') + '</p></button>';
    }).join('') || '<p class="muted">暂无精选条目</p>';

    var starterHTML = (data.starter_questions || []).map(function (q, i) {
      return '<li><button class="starter-q" data-q="' + esc(q) + '">' + (i + 1) + '. ' + esc(q) + '</button></li>';
    }).join('');

    box.innerHTML = '<section class="hero"><h2>' + esc(data.title || '本草纲目 · 本草知识门户') + '</h2>' +
      '<p>本草纲目结构化知识 · 原文溯源 · 关系图谱 · 可对话智能体</p></section>' +
      '<section class="metric-grid" aria-label="总览指标">' + metricsHTML + '</section>' +
      '<div class="home-cols">' +
      '<section class="panel"><h2>部类分布</h2><ul class="ben-list">' + bensHTML + '</ul></section>' +
      '<section class="panel"><h2>精选条目</h2><div class="featured-list">' + featuredHTML + '</div></section>' +
      '</div>' +
      '<section class="panel"><h2>试试这样问</h2><ul class="starter-list">' + starterHTML + '</ul></section>';

    box.querySelectorAll('.featured-card').forEach(function (b) {
      b.addEventListener('click', function () {
        location.hash = '#/herb/' + encodeURIComponent(b.dataset.name);
      });
    });
    box.querySelectorAll('.starter-q').forEach(function (b) {
      b.addEventListener('click', function () {
        window.Bencao.agent.ask(b.dataset.q);
      });
    });
  }

  /* ---------- 检索 ---------- */

  async function renderSearch(route) {
    var q = route.query.get('q') || '';
    var ben = route.query.get('ben') || '';
    var offset = parseInt(route.query.get('offset') || '0', 10) || 0;
    var hasQ = route.query.has('q');

    view.innerHTML = '<div class="page page-search">' +
      '<section class="panel search-box"><form id="search-form" role="search">' +
      '<input id="search-input" type="search" aria-label="搜索药材" placeholder="输入药材名、性味、主治、附方…" value="' + esc(q) + '">' +
      '<select id="search-ben" aria-label="按部类筛选"><option value="">全部部类</option>' +
      BENS.map(function (b) {
        return '<option value="' + esc(b) + '"' + (b === ben ? ' selected' : '') + '>' + esc(b) + '</option>';
      }).join('') +
      '</select><button type="submit">检索</button></form></section>' +
      '<section id="search-results" class="panel" aria-live="polite">' + stateHTML('loading', '正在检索') + '</section>' +
      '</div>';

    var box = view.firstElementChild;
    var resultsBox = box.querySelector('#search-results');
    box.querySelector('#search-form').addEventListener('submit', function (ev) {
      ev.preventDefault();
      var nq = box.querySelector('#search-input').value.trim();
      var nb = box.querySelector('#search-ben').value;
      location.hash = '#/search?q=' + encodeURIComponent(nq) + '&ben=' + encodeURIComponent(nb);
    });

    if (hasQ) await runSearch(q, ben, offset, resultsBox);
    else resultsBox.innerHTML = stateHTML('empty', '输入关键词开始检索，或直接点击「检索」浏览全部条目');
  }

  async function runSearch(q, ben, offset, box) {
    box.innerHTML = stateHTML('loading', '正在检索…');
    var data;
    try {
      data = await window.Bencao.api.search({ q: q, ben: ben, limit: 20, offset: offset });
    } catch (err) {
      box.innerHTML = stateHTML('error', err.message);
      return;
    }
    var items = data.items || [];
    if (!items.length) {
      box.innerHTML = stateHTML('empty', '没有找到匹配的条目');
      return;
    }
    var total = data.total || 0;
    var page = Math.floor(offset / 20) + 1;
    var pages = Math.max(1, Math.ceil(total / 20));
    var html = '<p class="result-count">共 ' + total + ' 条结果</p><ul class="result-list">';
    items.forEach(function (it) {
      var tags = (it.matched || []).map(function (t) {
        return '<span class="tag">命中：' + esc(t) + '</span>';
      }).join('');
      html += '<li class="result-item"><button class="result-link" data-name="' + esc(it.name) + '">' +
        '<span class="result-name">' + esc(it.name) + '</span>' +
        '<span class="muted">' + esc(it.volume || '') + ' · ' + esc(it.source || '') + '</span>' +
        '<span class="result-property">' + esc(it.property || '') + '</span>' +
        '<p>' + esc(it.indication_excerpt || '') + '</p>' + tags + '</button></li>';
    });
    html += '</ul><div class="pager">';
    if (page > 1) html += '<button data-offset="' + (offset - 20) + '">上一页</button>';
    html += '<span>第 ' + page + ' / ' + pages + ' 页</span>';
    if (page < pages) html += '<button data-offset="' + (offset + 20) + '">下一页</button>';
    html += '</div>';
    box.innerHTML = html;

    box.querySelectorAll('.result-link').forEach(function (btn) {
      btn.addEventListener('click', function () {
        location.hash = '#/herb/' + encodeURIComponent(btn.dataset.name);
      });
    });
    box.querySelectorAll('.pager button').forEach(function (b) {
      b.addEventListener('click', function () {
        location.hash = '#/search?q=' + encodeURIComponent(q) + '&ben=' + encodeURIComponent(ben) + '&offset=' + b.dataset.offset;
      });
    });
  }

  /* ---------- 条目详情 ---------- */

  async function renderHerb(name) {
    if (!name) {
      view.innerHTML = '<div class="page">' + stateHTML('error', '缺少药材名称') + '</div>';
      return;
    }
    view.innerHTML = '<div class="page page-herb">' + stateHTML('loading', '正在加载「' + esc(name) + '」') + '</div>';
    var box = view.firstElementChild;
    var data;
    try {
      data = await window.Bencao.api.herb(name);
    } catch (err) {
      box.innerHTML = stateHTML('error', err.message);
      return;
    }
    currentHerb = data.name || name;
    currentHerbCategory = data.category || '';
    pushHistory(currentHerb);
    var fav = isFav(currentHerb);
    var note = findNote(currentHerb);

    var sectionsHTML = (data.sections || []).filter(function (s) {
      return s && s.text;
    }).map(sectionHTML).join('');

    var quotesHTML = (data.origin_quotes || []).map(quoteHTML).join('');

    var relatedHTML = (data.related || []).map(function (r) {
      return '<li><button class="rel-link" data-name="' + esc(r.name) + '">' + esc(r.name) +
        '<span class="muted">' + esc(r.reason || '') + '</span></button></li>';
    }).join('');

    box.innerHTML = '<article class="herb-detail">' +
      '<header class="herb-head">' +
      '<p class="breadcrumb"><a href="#/search?q=' + encodeURIComponent(data.ben || '') + '&ben=' + encodeURIComponent(data.ben || '') + '">' + esc(data.ben || '本草纲目') + '</a> / ' + esc(data.volume || '') + '</p>' +
      '<h2>' + esc(data.name) + '</h2>' +
      '<p class="muted">' + esc(data.category || '') + ' · 出处：' + esc(data.source || '未载') + '</p>' +
      '<div class="herb-actions">' +
      '<button id="fav-btn" aria-pressed="' + fav + '">' + (fav ? '已收藏' : '收藏') + '</button>' +
      '<button id="note-btn" aria-expanded="false">笔记</button>' +
      '<a class="btn" href="#/graph/' + encodeURIComponent(data.name) + '">查看图谱</a>' +
      '</div>' +
      '<div id="note-editor" class="note-editor" hidden>' +
      '<textarea id="note-input" aria-label="笔记内容">' + esc(note ? note.text : '') + '</textarea>' +
      '<div><button id="note-save" class="btn">保存笔记</button></div>' +
      '</div>' +
      '</header>' +
      '<section class="panel"><h3>原文出处</h3><div class="quote-list">' + (quotesHTML || '<p class="muted">暂无原文片段</p>') + '</div></section>' +
      '<section class="panel"><h3>关联图谱（1 跳）</h3><div id="thumb" class="thumb"></div></section>' +
      '<section class="panel"><h3>相关条目</h3><ul class="rel-list">' + (relatedHTML || '<li class="muted">暂无相关条目</li>') + '</ul></section>' +
      (data.illustration && data.illustration.url
        ? '<section class="panel"><h3>书影</h3><img class="illus" src="' + esc(data.illustration.url) + '" alt="' + esc(data.name) + '书影" loading="lazy"></section>'
        : '') +
      '<div class="sections">' + (sectionsHTML || '<p class="muted">暂无栏目内容</p>') + '</div>' +
      '</article>';

    bindHerb(box, currentHerb);
    renderThumb(data.graph, box.querySelector('#thumb'));
  }

  function bindHerb(box, name) {
    var favBtn = box.querySelector('#fav-btn');
    favBtn.addEventListener('click', function () {
      var fav = toggleFav(name, currentHerbCategory);
      favBtn.setAttribute('aria-pressed', String(fav));
      favBtn.textContent = fav ? '已收藏' : '收藏';
    });

    var noteBtn = box.querySelector('#note-btn');
    var editor = box.querySelector('#note-editor');
    noteBtn.addEventListener('click', function () {
      var hidden = editor.hidden;
      editor.hidden = !hidden;
      noteBtn.setAttribute('aria-expanded', String(hidden));
      if (!hidden) box.querySelector('#note-input').focus();
    });

    box.querySelector('#note-save').addEventListener('click', function () {
      saveNote(name, box.querySelector('#note-input').value);
      editor.hidden = true;
      noteBtn.setAttribute('aria-expanded', 'false');
      noteBtn.textContent = '笔记 ✓';
    });

    box.querySelectorAll('.rel-link').forEach(function (b) {
      b.addEventListener('click', function () {
        location.hash = '#/herb/' + encodeURIComponent(b.dataset.name);
      });
    });
  }

  function renderThumb(graph, box) {
    if (!graph || !graph.nodes || !graph.nodes.length) {
      box.innerHTML = '<p class="muted">暂无图谱数据</p>';
      return;
    }
    var svg = window.Bencao.graph.render(graph.nodes, graph.edges || [], {
      width: 340,
      height: 210,
      onNodeClick: function (node) {
        if (node.type === 'Herb') {
          location.hash = '#/herb/' + encodeURIComponent(node.label || node.id);
        }
      }
    });
    box.appendChild(svg);
  }

  /* ---------- 图谱 ---------- */

  async function renderGraph(route) {
    var name = safeDecode(route.seg[1]);
    var depth = route.query.get('depth') === '2' ? 2 : 1;
    view.innerHTML = '<div class="page page-graph">' + stateHTML('loading', '正在加载图谱') + '</div>';
    var box = view.firstElementChild;
    await loadGraph(box, name, depth);
  }

  async function loadGraph(box, name, depth) {
    box.innerHTML = '<section class="graph-head"><h2>「' + esc(name) + '」关系图谱</h2>' +
      '<div class="depth-switch" role="group" aria-label="切换图谱深度">' +
      '<button data-depth="1"' + (depth === 1 ? ' class="active"' : '') + '>1 跳</button>' +
      '<button data-depth="2"' + (depth === 2 ? ' class="active"' : '') + '>2 跳</button>' +
      '</div>' +
      '<div class="muted" id="graph-note">' + stateHTML('loading', '正在加载') + '</div></section>' +
      '<div id="graph-stage"></div><div id="graph-legend" class="graph-legend"></div>';

    box.querySelectorAll('.depth-switch button').forEach(function (b) {
      b.addEventListener('click', function () {
        var d = b.dataset.depth;
        location.hash = '#/graph/' + encodeURIComponent(name) + (d === '2' ? '?depth=2' : '');
      });
    });

    var stage = box.querySelector('#graph-stage');
    var note = box.querySelector('#graph-note');
    var legend = box.querySelector('#graph-legend');
    var data;
    try {
      data = await window.Bencao.api.subgraph(name, depth, 80);
    } catch (err) {
      stage.innerHTML = stateHTML('error', err.message);
      note.textContent = '';
      return;
    }
    var nodes = data.nodes || [];
    var edges = data.edges || [];
    if (!nodes.length) {
      stage.innerHTML = stateHTML('empty', '该药材暂无图谱数据');
      note.textContent = '';
      return;
    }
    note.textContent = nodes.length + ' 个节点 · ' + edges.length + ' 条关系' + (data.truncated ? ' · 超出上限已截断' : '');
    legend.innerHTML = window.Bencao.graph.legend(nodes);
    var svg = window.Bencao.graph.render(nodes, edges, {
      width: 780,
      height: 560,
      onNodeClick: function (node) {
        if (node.type === 'Herb') {
          location.hash = '#/herb/' + encodeURIComponent(node.label || node.id);
        }
      }
    });
    stage.appendChild(svg);
  }

  /* ---------- 原文 ---------- */

  async function renderClassics(route) {
    var q = route.query.get('q') || '';
    var line = route.query.get('line') || '';
    view.innerHTML = '<div class="page page-classics">' + stateHTML('loading', '正在加载古籍页图') + '</div>';
    var box = view.firstElementChild;
    var data;
    try {
      data = await window.Bencao.api.classics();
    } catch (err) {
      box.innerHTML = stateHTML('error', err.message);
      return;
    }
    var volumes = data.volumes || [];
    if (!volumes.length) {
      box.innerHTML = stateHTML('empty', '暂无古籍页图');
      return;
    }

    box.innerHTML = '<div class="classics-layout">' +
      '<section class="panel text-search-panel"><h3>全文检索</h3>' +
      '<form id="text-search-form"><input id="text-search-input" type="search" aria-label="全文检索" placeholder="在原文中检索…" value="' + esc(q) + '"><button type="submit">检索</button></form>' +
      '<div id="text-results" aria-live="polite"></div></section>' +
      '<section class="panel classics-viewer"><div class="vol-tabs" role="tablist" aria-label="选择卷册"></div>' +
      '<div class="page-stage"><img id="page-img" class="page-img" alt="古籍页图"></div>' +
      '<div class="page-nav"><button id="prev-page">上一页</button><span id="page-label"></span><button id="next-page">下一页</button></div>' +
      '</section></div>';

    var state = { volIndex: 0, pageIndex: 0 };
    var tabsBox = box.querySelector('.vol-tabs');

    volumes.forEach(function (v, idx) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'vol-tab';
      b.textContent = v.title || v.id;
      b.setAttribute('role', 'tab');
      b.setAttribute('aria-label', '切换到' + (v.title || v.id));
      b.addEventListener('click', function () {
        state.volIndex = idx;
        state.pageIndex = 0;
        syncTabs();
        renderPage();
      });
      tabsBox.appendChild(b);
    });

    function currentVolume() { return volumes[state.volIndex]; }

    function syncTabs() {
      tabsBox.querySelectorAll('.vol-tab').forEach(function (t, i) {
        t.classList.toggle('active', i === state.volIndex);
      });
    }

    function renderPage() {
      var v = currentVolume();
      var p = v.pages[state.pageIndex];
      var img = box.querySelector('#page-img');
      var label = box.querySelector('#page-label');
      if (!p) {
        img.removeAttribute('src');
        label.textContent = '本卷暂无页图';
        box.querySelector('#prev-page').disabled = true;
        box.querySelector('#next-page').disabled = true;
        return;
      }
      img.src = p.image_url || window.Bencao.api.classicsImageUrl(v.id, p.page);
      img.alt = (p.herb ? p.herb + ' · ' : '') + (v.title || v.id) + ' 第 ' + p.page + ' 页';
      label.textContent = '第 ' + (state.pageIndex + 1) + ' / ' + v.pages.length + ' 页' + (p.herb ? ' · ' + p.herb : '');
      box.querySelector('#prev-page').disabled = state.pageIndex === 0 && state.volIndex === 0;
      box.querySelector('#next-page').disabled = state.pageIndex === v.pages.length - 1 && state.volIndex === volumes.length - 1;
    }

    function step(delta) {
      var v = currentVolume();
      var next = state.pageIndex + delta;
      if (next >= 0 && next < v.pages.length) {
        state.pageIndex = next;
        renderPage();
        return;
      }
      if (delta > 0 && state.volIndex < volumes.length - 1) {
        state.volIndex += 1;
        state.pageIndex = 0;
        syncTabs();
        renderPage();
        return;
      }
      if (delta < 0 && state.volIndex > 0) {
        state.volIndex -= 1;
        state.pageIndex = volumes[state.volIndex].pages.length - 1;
        syncTabs();
        renderPage();
      }
    }

    box.querySelector('#prev-page').addEventListener('click', function () { step(-1); });
    box.querySelector('#next-page').addEventListener('click', function () { step(1); });
    box.querySelector('#text-search-form').addEventListener('submit', function (ev) {
      ev.preventDefault();
      var nq = box.querySelector('#text-search-input').value.trim();
      history.replaceState(null, '', '#/classics' + (nq ? '?q=' + encodeURIComponent(nq) : ''));
      runTextSearch(nq, box.querySelector('#text-results'), '');
    });

    syncTabs();
    renderPage();
    if (q) runTextSearch(q, box.querySelector('#text-results'), line);
    else box.querySelector('#text-results').innerHTML = stateHTML('empty', '输入关键词检索原文片段');
  }

  async function runTextSearch(q, box, line) {
    if (!q) {
      box.innerHTML = stateHTML('empty', '输入关键词检索原文片段');
      return;
    }
    box.innerHTML = stateHTML('loading', '正在检索原文…');
    var data;
    try {
      data = await window.Bencao.api.textSearch({ q: q, limit: 10, context: 60 });
    } catch (err) {
      box.innerHTML = stateHTML('error', err.message);
      return;
    }
    var items = data.items || [];
    if (!items.length) {
      box.innerHTML = stateHTML('empty', '没有找到匹配的原文片段');
      return;
    }
    var html = '<p class="result-count">共 ' + (data.total || 0) + ' 处命中</p><ul class="text-hits">';
    items.forEach(function (it) {
      var herbPart = it.herb
        ? '<button class="ref-chip" data-herb="' + esc(it.herb) + '">查看药材：' + esc(it.herb) + '</button>'
        : '';
      html += '<li class="text-hit" data-line="' + esc(it.line) + '">' +
        '<p class="snippet">' + highlight(it.snippet || '', it.matches || []) + '</p>' +
        '<span class="muted">第 ' + esc(it.line) + ' 行 · ' + esc(it.chapter || '未定卷次') + '</span>' + herbPart + '</li>';
    });
    html += '</ul>';
    box.innerHTML = html;
    box.querySelectorAll('.text-hit [data-herb]').forEach(function (b) {
      b.addEventListener('click', function () {
        location.hash = '#/herb/' + encodeURIComponent(b.dataset.herb);
      });
    });
    if (line) {
      var target = box.querySelector('.text-hit[data-line="' + line + '"]');
      if (target) target.scrollIntoView({ block: 'center' });
    }
  }

  /* ---------- 我的 ---------- */

  async function renderMe() {
    view.innerHTML = '<div class="page page-me">' + stateHTML('loading', '正在读取本地数据') + '</div>';
    await new Promise(function (r) { setTimeout(r, 0); });
    var box = view.firstElementChild;
    var favList, noteList, histList;
    try {
      favList = favs();
      noteList = notes();
      histList = hist();
    } catch (err) {
      box.innerHTML = stateHTML('error', '无法读取本地存储：' + err.message);
      return;
    }

    var favHTML = favList.length ? favList.map(function (f) {
      return '<li class="me-item"><div class="grow"><a href="#/herb/' + encodeURIComponent(f.name) + '">' + esc(f.name) + '</a>' +
        '<span class="muted">' + esc(f.category || '') + '</span></div>' +
        '<button data-fav-del="' + esc(f.name) + '">移除</button></li>';
    }).join('') : '<li class="muted">暂无收藏</li>';

    var noteHTML = noteList.length ? noteList.map(function (n) {
      return '<li class="me-item"><div class="grow"><a href="#/herb/' + encodeURIComponent(n.name) + '">' + esc(n.name) + '</a>' +
        '<span class="muted">' + esc(new Date(n.time).toLocaleString('zh-CN')) + '</span>' +
        '<textarea class="note-textarea" data-note-name="' + esc(n.name) + '" aria-label="编辑笔记">' + esc(n.text) + '</textarea></div>' +
        '<button data-note-save="' + esc(n.name) + '">保存</button>' +
        '<button data-note-del="' + esc(n.name) + '">删除</button></li>';
    }).join('') : '<li class="muted">暂无笔记</li>';

    var histHTML = histList.length ? histList.map(function (h) {
      return '<li class="me-item"><div class="grow"><a href="#/herb/' + encodeURIComponent(h) + '">' + esc(h) + '</a></div>' +
        '<button data-hist-del="' + esc(h) + '">移除</button></li>';
    }).join('') : '<li class="muted">暂无浏览历史</li>';

    box.innerHTML = '<section class="panel"><h2>收藏</h2><ul class="me-list">' + favHTML + '</ul></section>' +
      '<section class="panel"><h2>笔记</h2><ul class="me-list">' + noteHTML + '</ul></section>' +
      '<section class="panel"><h2>浏览历史（最近 ' + histList.length + ' / 50）</h2><ul class="me-list">' + histHTML + '</ul>' +
      (histList.length ? '<p><button id="hist-clear" class="btn">清空历史</button></p>' : '') + '</section>';

    box.querySelectorAll('[data-fav-del]').forEach(function (b) {
      b.addEventListener('click', function () {
        removeFav(b.dataset.favDel);
        renderMe();
      });
    });
    box.querySelectorAll('[data-note-save]').forEach(function (b) {
      b.addEventListener('click', function () {
        var ta = box.querySelector('.note-textarea[data-note-name="' + b.dataset.noteSave + '"]');
        if (ta) saveNote(b.dataset.noteSave, ta.value);
        renderMe();
      });
    });
    box.querySelectorAll('[data-note-del]').forEach(function (b) {
      b.addEventListener('click', function () {
        deleteNote(b.dataset.noteDel);
        renderMe();
      });
    });
    box.querySelectorAll('[data-hist-del]').forEach(function (b) {
      b.addEventListener('click', function () {
        removeHistory(b.dataset.histDel);
        renderMe();
      });
    });
    var clear = box.querySelector('#hist-clear');
    if (clear) {
      clear.addEventListener('click', function () {
        writeLS(LS.history, []);
        renderMe();
      });
    }
  }

  /* ---------- 路由与启动 ---------- */

  function render() {
    var route = parseRoute();
    var seg0 = route.seg[0];
    updateNav(seg0);
    if (seg0 === 'home') renderHome();
    else if (seg0 === 'search') renderSearch(route);
    else if (seg0 === 'herb' && route.seg[1]) renderHerb(safeDecode(route.seg[1]));
    else if (seg0 === 'graph' && route.seg[1]) renderGraph(route);
    else if (seg0 === 'classics') renderClassics(route);
    else if (seg0 === 'me') renderMe();
    else location.replace('#/home');
  }

  app.currentHerbContext = function () {
    return currentHerb ? { herb: currentHerb } : undefined;
  };

  function init() {
    view.addEventListener('click', function (ev) {
      if (ev.target.closest('[data-retry]')) render();
    });
    window.Bencao.agent.init();
    window.addEventListener('hashchange', render);
    render();
  }

  window.Bencao.app = app;

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
