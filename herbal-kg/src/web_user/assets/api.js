(function () {
  'use strict';
  window.Bencao = window.Bencao || {};
  var api = {};

  function buildQuery(params) {
    var p = new URLSearchParams();
    Object.keys(params || {}).forEach(function (k) {
      var v = params[k];
      if (v === undefined || v === null) return;
      p.set(k, String(v));
    });
    return p.toString();
  }

  async function getJSON(path, params) {
    var qs = buildQuery(params);
    var url = qs ? path + '?' + qs : path;
    var res;
    try {
      res = await fetch(url, { headers: { Accept: 'application/json' } });
    } catch (err) {
      var netErr = new Error('网络请求失败：' + err.message);
      netErr.status = 0;
      throw netErr;
    }
    if (!res.ok) {
      var detail = '请求失败（' + res.status + '）';
      try {
        var body = await res.json();
        if (body && body.detail) detail = body.detail;
      } catch (ignore) { /* 非 JSON 错误体，保留默认提示 */ }
      var httpErr = new Error(detail);
      httpErr.status = res.status;
      throw httpErr;
    }
    return res.json();
  }

  api.health = function () {
    return getJSON('/api/user/health');
  };

  api.overview = function () {
    return getJSON('/api/user/overview');
  };

  api.search = function (params) {
    return getJSON('/api/user/search', {
      q: params.q || '',
      ben: params.ben || '',
      limit: params.limit || 20,
      offset: params.offset || 0
    });
  };

  api.herb = function (name) {
    return getJSON('/api/user/herbs/' + encodeURIComponent(name));
  };

  api.subgraph = function (name, depth, limit) {
    return getJSON('/api/user/herbs/' + encodeURIComponent(name) + '/subgraph', {
      depth: depth,
      limit: limit || 80
    });
  };

  api.textSearch = function (params) {
    return getJSON('/api/user/text/search', {
      q: params.q || '',
      limit: params.limit || 10,
      context: params.context || 60
    });
  };

  api.classics = function () {
    return getJSON('/api/user/classics');
  };

  api.classicsImageUrl = function (volume, page) {
    return '/api/user/classics/' + encodeURIComponent(volume) + '/' + encodeURIComponent(page) + '.jpg';
  };

  api.recommend = function (params) {
    return getJSON('/api/user/recommend', {
      seen: params.seen || '',
      limit: params.limit || 6
    });
  };

  api.agentMeta = function () {
    return getJSON('/api/agent/meta');
  };

  api.chatStream = async function (messages, handlers, context) {
    var onMeta = (handlers && handlers.onMeta) || function () {};
    var onRefs = (handlers && handlers.onRefs) || function () {};
    var onDelta = (handlers && handlers.onDelta) || function () {};
    var onDone = (handlers && handlers.onDone) || function () {};
    var onError = (handlers && handlers.onError) || function () {};

    var res;
    try {
      var payload = { messages: messages };
      if (context) payload.context = context;
      res = await fetch('/api/agent/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'text/event-stream'
        },
        body: JSON.stringify(payload)
      });
    } catch (err) {
      onError({ code: 'network', message: '网络请求失败：' + err.message });
      return;
    }

    if (!res.ok) {
      var detail = '请求失败（' + res.status + '）';
      try {
        var body = await res.json();
        if (body && body.detail) detail = body.detail;
      } catch (ignore) { /* 非 JSON 错误体 */ }
      onError({ code: 'http', message: detail });
      return;
    }

    if (!res.body || !res.body.getReader) {
      onError({ code: 'stream', message: '当前浏览器不支持流式读取' });
      return;
    }

    var reader = res.body.getReader();
    var decoder = new TextDecoder('utf-8');
    var buffer = '';
    var eventName = 'message';
    var dataLines = [];

    function dispatch() {
      if (!dataLines.length) return;
      var payload = null;
      try {
        payload = JSON.parse(dataLines.join('\n'));
      } catch (err) {
        payload = { text: dataLines.join('\n') };
      }
      if (eventName === 'meta') onMeta(payload || {});
      else if (eventName === 'refs') onRefs(Array.isArray(payload) ? payload : []);
      else if (eventName === 'delta') onDelta({ text: payload && payload.text ? payload.text : '' });
      else if (eventName === 'done') onDone(payload || {});
      else if (eventName === 'error') onError(payload || { code: 'unknown', message: '智能体返回错误' });
    }

    function consumeLine(line) {
      if (line === '') {
        dispatch();
        eventName = 'message';
        dataLines = [];
        return;
      }
      if (line.indexOf('event:') === 0) eventName = line.slice(6).trim();
      else if (line.indexOf('data:') === 0) dataLines.push(line.slice(5).replace(/^ /, ''));
    }

    try {
      while (true) {
        var step = await reader.read();
        if (step.done) break;
        buffer += decoder.decode(step.value, { stream: true });
        var lines = buffer.split(/\r?\n/);
        buffer = lines.pop();
        for (var i = 0; i < lines.length; i++) consumeLine(lines[i]);
      }
      buffer += decoder.decode();
      var tail = buffer.split(/\r?\n/);
      for (var j = 0; j < tail.length; j++) consumeLine(tail[j]);
      dispatch();
    } catch (err) {
      onError({ code: 'read', message: '读取流中断：' + err.message });
    }
  };

  window.Bencao.api = api;
})();
