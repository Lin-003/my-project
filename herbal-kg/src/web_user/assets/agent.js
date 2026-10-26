(function () {
  'use strict';
  window.Bencao = window.Bencao || {};
  var agent = {};

  var panel = null;
  var fab = null;
  var messagesBox = null;
  var input = null;
  var sendBtn = null;
  var metaLine = null;
  var statusLine = null;
  var streaming = false;
  var meta = null;

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }

  function buildPanel() {
    fab = el('button', 'agent-fab', '问');
    fab.setAttribute('aria-label', '打开智能体对话面板');
    fab.setAttribute('aria-expanded', 'false');

    panel = el('section', 'agent-panel');
    panel.hidden = true;
    panel.setAttribute('aria-label', '智能体对话面板');

    var head = el('header', 'agent-head');
    var title = el('div', 'agent-title', '本草问答');
    metaLine = el('p', 'agent-meta', '正在获取适配器信息…');
    var close = el('button', 'agent-close', '收起');
    close.setAttribute('aria-label', '收起面板');
    head.appendChild(title);
    head.appendChild(metaLine);
    head.appendChild(close);

    messagesBox = el('div', 'agent-messages');
    messagesBox.setAttribute('role', 'log');
    messagesBox.setAttribute('aria-live', 'polite');

    var form = el('form', 'agent-form');
    input = el('textarea', 'agent-input');
    input.setAttribute('rows', '2');
    input.setAttribute('aria-label', '输入问题');
    input.setAttribute('placeholder', '例如：李时珍如何论述何首乌的炮制方法？');
    statusLine = el('p', 'agent-status', '');
    sendBtn = el('button', 'agent-send', '发送');
    sendBtn.type = 'submit';
    var actions = el('div', 'agent-actions');
    actions.appendChild(statusLine);
    actions.appendChild(sendBtn);
    form.appendChild(input);
    form.appendChild(actions);

    panel.appendChild(head);
    panel.appendChild(messagesBox);
    panel.appendChild(form);
    document.body.appendChild(fab);
    document.body.appendChild(panel);
  }

  function scrollBottom() {
    messagesBox.scrollTop = messagesBox.scrollHeight;
  }

  function setStreaming(on) {
    streaming = on;
    sendBtn.disabled = on;
  }

  function appendUser(text) {
    var row = el('div', 'msg msg-user', text);
    messagesBox.appendChild(row);
    scrollBottom();
  }

  function appendBot() {
    var row = el('div', 'msg msg-bot');
    var refs = el('div', 'agent-refs');
    var body = el('div', 'msg-text');
    row.appendChild(refs);
    row.appendChild(body);
    messagesBox.appendChild(row);
    scrollBottom();
    row._refs = refs;
    row._body = body;
    row._pending = '';
    row._timer = null;
    return row;
  }

  function pushDelta(row, text) {
    if (!text) return;
    row._pending += text;
    if (row._timer) return;
    row._timer = setInterval(function () {
      if (row._pending) {
        var chunk = row._pending.slice(0, 2);
        row._pending = row._pending.slice(2);
        row._body.textContent += chunk;
        scrollBottom();
      } else {
        clearInterval(row._timer);
        row._timer = null;
      }
    }, 16);
  }

  function flushDelta(row) {
    if (row._pending) {
      row._body.textContent += row._pending;
      row._pending = '';
    }
    if (row._timer) {
      clearInterval(row._timer);
      row._timer = null;
    }
    scrollBottom();
  }

  function renderRefs(box, refs) {
    box.textContent = '';
    (refs || []).forEach(function (r) {
      var chip = el('button', 'ref-chip');
      if (r.type === 'herb') {
        chip.textContent = '药材 · ' + (r.name || '');
        chip.addEventListener('click', function () {
          location.hash = '#/herb/' + encodeURIComponent(r.name || '');
        });
      } else if (r.type === 'text') {
        chip.textContent = '原文 · L' + (r.line || '');
        if (r.snippet) chip.title = r.snippet;
        chip.addEventListener('click', function () {
          var q = r.herb ? '?q=' + encodeURIComponent(r.herb) : '';
          location.hash = '#/classics' + q;
        });
      } else {
        chip.textContent = r.type || '引用';
      }
      box.appendChild(chip);
    });
  }

  function renderMeta() {
    if (!meta) return;
    var adapter = meta.adapter || '未知';
    var hint = meta.hint || '';
    metaLine.textContent = '适配器 ' + adapter + (hint ? ' · ' + hint : '');
    metaLine.title = metaLine.textContent;
  }

  async function refreshMeta() {
    try {
      meta = await window.Bencao.api.agentMeta();
      renderMeta();
    } catch (err) {
      meta = null;
      metaLine.textContent = '适配器信息不可用';
      metaLine.title = err.message;
    }
  }

  async function send() {
    if (streaming) return;
    var text = input.value.trim();
    if (!text) return;
    input.value = '';
    appendUser(text);
    await refreshMeta();
    var row = appendBot();
    setStreaming(true);
    var started = Date.now();

    var handlers = {
      onMeta: function (m) {
        statusLine.textContent = '适配器 ' + (m && m.adapter ? m.adapter : '') +
          ' · 模型 ' + (m && m.model ? m.model : '');
      },
      onRefs: function (refs) {
        renderRefs(row._refs, refs);
      },
      onDelta: function (d) {
        pushDelta(row, d.text);
      },
      onDone: function (d) {
        flushDelta(row);
        var ms = d && d.elapsed_ms != null ? d.elapsed_ms : (Date.now() - started);
        statusLine.textContent = '完成 · 耗时 ' + ms + ' 毫秒';
        setStreaming(false);
      },
      onError: function (e) {
        flushDelta(row);
        row.classList.add('error-msg');
        if (!row._body.textContent) {
          row._body.textContent = '抱歉，智能体暂时不可用：' + (e && e.message ? e.message : '未知错误');
        }
        statusLine.textContent = '出错了';
        setStreaming(false);
      }
    };

    var context = (window.Bencao.app && window.Bencao.app.currentHerbContext)
      ? window.Bencao.app.currentHerbContext()
      : undefined;

    window.Bencao.api.chatStream([{ role: 'user', content: text }], handlers, context);
  }

  agent.init = function () {
    if (panel) return;
    buildPanel();
    fab.addEventListener('click', agent.toggle);
    panel.querySelector('.agent-close').addEventListener('click', agent.close);
    panel.querySelector('.agent-form').addEventListener('submit', function (ev) {
      ev.preventDefault();
      send();
    });
    input.addEventListener('keydown', function (ev) {
      if (ev.key === 'Enter' && !ev.shiftKey) {
        ev.preventDefault();
        send();
      }
    });
    refreshMeta();
  };

  agent.open = function () {
    panel.hidden = false;
    fab.setAttribute('aria-expanded', 'true');
    input.focus();
  };

  agent.close = function () {
    panel.hidden = true;
    fab.setAttribute('aria-expanded', 'false');
  };

  agent.toggle = function () {
    if (panel.hidden) agent.open();
    else agent.close();
  };

  agent.ask = function (question) {
    agent.open();
    input.value = question;
    send();
  };

  window.Bencao.agent = agent;
})();
