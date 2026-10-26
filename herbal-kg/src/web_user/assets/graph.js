(function () {
  'use strict';
  window.Bencao = window.Bencao || {};
  var graph = {};

  var TYPE_COLORS = {
    Herb: '#173c36',
    Formula: '#4a6b57',
    Book: '#8a6d3b',
    Alias: '#7a5c8c',
    Origin: '#3b6f8a',
    Indication: '#9c3a2a',
    Meridian: '#5c7a9c',
    Property: '#b0562f',
    Part: '#6f7d3b',
    Harvest: '#8a7d3b',
    ProcessingMethod: '#7a5c8c',
    Person: '#3b8a7a',
    Category: '#8a4a3b',
    ClassicalText: '#5c6f8a',
    Conflict: '#9c3a2a',
    Drug: '#4a6b57',
    Pattern: '#8a5c3b',
    Acupoint: '#3b6f8a'
  };

  var TYPE_LABELS = {
    Herb: '药材',
    Formula: '方剂',
    Book: '古籍',
    Alias: '别名',
    Origin: '产地',
    Indication: '主治',
    Meridian: '归经',
    Property: '性味',
    Part: '部位',
    Harvest: '采收',
    ProcessingMethod: '炮制',
    Person: '人物',
    Category: '部类',
    ClassicalText: '古籍文本',
    Conflict: '配伍禁忌',
    Drug: '药物',
    Pattern: '证候',
    Acupoint: '穴位'
  };

  function colorFor(type) {
    return TYPE_COLORS[type] || '#5a6e6a';
  }

  function labelFor(type) {
    return TYPE_LABELS[type] || type || '节点';
  }

  function seededRandom(seed) {
    var s = seed >>> 0;
    return function () {
      s = (s * 1664525 + 1013904223) >>> 0;
      return s / 4294967296;
    };
  }

  graph.layout = function (nodes, edges, width, height) {
    var rand = seededRandom(42);
    var pos = {};
    var i, j;
    for (i = 0; i < nodes.length; i++) {
      var angle = rand() * Math.PI * 2;
      var radius = Math.min(width, height) * 0.42 * Math.sqrt(rand());
      pos[nodes[i].id] = {
        x: width / 2 + Math.cos(angle) * radius,
        y: height / 2 + Math.sin(angle) * radius
      };
    }

    var focus = null;
    for (i = 0; i < nodes.length; i++) {
      if (nodes[i].focus) { focus = nodes[i]; break; }
    }
    if (!focus) {
      for (i = 0; i < nodes.length; i++) {
        if (nodes[i].type === 'Herb') { focus = nodes[i]; break; }
      }
    }
    if (!focus && nodes.length) focus = nodes[0];

    var k = Math.sqrt((width * height) / Math.max(nodes.length, 1)) * 1.15;

    for (var iter = 0; iter < 260; iter++) {
      for (i = 0; i < nodes.length; i++) {
        for (j = i + 1; j < nodes.length; j++) {
          var a = pos[nodes[i].id];
          var b = pos[nodes[j].id];
          var dx = a.x - b.x;
          var dy = a.y - b.y;
          var d2 = dx * dx + dy * dy;
          if (d2 < 1) {
            dx = rand() - 0.5;
            dy = rand() - 0.5;
            d2 = dx * dx + dy * dy;
          }
          var d = Math.sqrt(d2);
          var f = (k * k) / d * 0.045;
          var fx = (dx / d) * f;
          var fy = (dy / d) * f;
          a.x += fx; a.y += fy;
          b.x -= fx; b.y -= fy;
        }
      }

      for (i = 0; i < edges.length; i++) {
        var e = edges[i];
        var s = pos[e.source];
        var t = pos[e.target];
        if (!s || !t) continue;
        var ex = t.x - s.x;
        var ey = t.y - s.y;
        var ed = Math.sqrt(ex * ex + ey * ey) || 1;
        var ef = (ed - k) * 0.02;
        var efx = (ex / ed) * ef;
        var efy = (ey / ed) * ef;
        s.x += efx; s.y += efy;
        t.x -= efx; t.y -= efy;
      }

      for (i = 0; i < nodes.length; i++) {
        var p = pos[nodes[i].id];
        p.x += (width / 2 - p.x) * 0.03;
        p.y += (height / 2 - p.y) * 0.03;
      }

      if (focus && pos[focus.id]) {
        pos[focus.id].x = width / 2;
        pos[focus.id].y = height / 2;
      }
    }

    var margin = 42;
    for (i = 0; i < nodes.length; i++) {
      var n = nodes[i];
      var q = pos[n.id];
      q.x = Math.max(margin, Math.min(width - margin, q.x));
      q.y = Math.max(margin + 10, Math.min(height - margin, q.y));
      n.x = q.x;
      n.y = q.y;
    }
    return nodes;
  };

  graph.render = function (nodes, edges, opts) {
    opts = opts || {};
    var width = opts.width || 780;
    var height = opts.height || 560;
    var onNodeClick = opts.onNodeClick || function () {};
    var NS = 'http' + '://www.w3.org/2000/svg';

    graph.layout(nodes, edges || [], width, height);

    var byId = {};
    for (var i = 0; i < nodes.length; i++) byId[nodes[i].id] = nodes[i];

    var svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 ' + width + ' ' + height);
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', '药材关系图谱');
    svg.classList.add('graph-svg');

    var defs = document.createElementNS(NS, 'defs');
    var marker = document.createElementNS(NS, 'marker');
    marker.setAttribute('id', 'arrow-' + Math.random().toString(36).slice(2, 8));
    marker.setAttribute('viewBox', '0 0 8 8');
    marker.setAttribute('refX', '8');
    marker.setAttribute('refY', '4');
    marker.setAttribute('markerWidth', '7');
    marker.setAttribute('markerHeight', '7');
    marker.setAttribute('orient', 'auto');
    var path = document.createElementNS(NS, 'path');
    path.setAttribute('d', 'M0,0 L8,4 L0,8 Z');
    path.setAttribute('fill', '#b0a58c');
    marker.appendChild(path);
    defs.appendChild(marker);
    svg.appendChild(defs);

    var edgeGroup = document.createElementNS(NS, 'g');
    for (i = 0; i < edges.length; i++) {
      var e = edges[i];
      var s = byId[e.source];
      var t = byId[e.target];
      if (!s || !t) continue;
      var line = document.createElementNS(NS, 'line');
      line.setAttribute('x1', s.x);
      line.setAttribute('y1', s.y);
      line.setAttribute('x2', t.x);
      line.setAttribute('y2', t.y);
      line.setAttribute('stroke', '#b0a58c');
      line.setAttribute('stroke-width', '1');
      line.setAttribute('marker-end', 'url(#' + marker.getAttribute('id') + ')');
      edgeGroup.appendChild(line);

      var lx = (s.x + t.x) / 2;
      var ly = (s.y + t.y) / 2 - 4;
      var label = document.createElementNS(NS, 'text');
      label.setAttribute('x', lx);
      label.setAttribute('y', ly);
      label.setAttribute('text-anchor', 'middle');
      label.setAttribute('font-size', '9');
      label.setAttribute('fill', '#8a7f68');
      label.textContent = e.label || e.type || '';
      edgeGroup.appendChild(label);
    }
    svg.appendChild(edgeGroup);

    var nodeGroup = document.createElementNS(NS, 'g');
    for (i = 0; i < nodes.length; i++) {
      var n = nodes[i];
      var isHerb = n.type === 'Herb';
      var r = n.focus ? 11 : (isHerb ? 8 : 6);
      var g = document.createElementNS(NS, 'g');
      g.setAttribute('transform', 'translate(' + n.x + ',' + n.y + ')');

      if (isHerb) {
        g.setAttribute('tabindex', '0');
        g.setAttribute('role', 'button');
        g.setAttribute('aria-label', '药材：' + n.label + '，点击查看详情');
      } else {
        g.setAttribute('aria-label', labelFor(n.type) + '：' + n.label);
      }

      var title = document.createElementNS(NS, 'title');
      title.textContent = labelFor(n.type) + '：' + n.label;
      g.appendChild(title);

      var circle = document.createElementNS(NS, 'circle');
      circle.setAttribute('r', r);
      circle.setAttribute('fill', colorFor(n.type));
      if (n.focus) {
        circle.setAttribute('stroke', '#9c3a2a');
        circle.setAttribute('stroke-width', '2.5');
      } else {
        circle.setAttribute('stroke', '#f6f1e7');
        circle.setAttribute('stroke-width', '1.5');
      }
      g.appendChild(circle);

      var text = document.createElementNS(NS, 'text');
      text.setAttribute('y', r + 13);
      text.setAttribute('text-anchor', 'middle');
      text.setAttribute('font-size', n.focus ? '12' : '10');
      text.setAttribute('fill', isHerb ? '#173c36' : '#4a4438');
      text.textContent = n.label || n.id;
      g.appendChild(text);

      g.addEventListener('click', function (node) {
        return function () {
          if (node.type === 'Herb') onNodeClick(node);
        };
      }(n));
      g.addEventListener('keydown', function (node) {
        return function (ev) {
          if ((ev.key === 'Enter' || ev.key === ' ') && node.type === 'Herb') {
            ev.preventDefault();
            onNodeClick(node);
          }
        };
      }(n));

      nodeGroup.appendChild(g);
    }
    svg.appendChild(nodeGroup);
    return svg;
  };

  graph.legend = function (nodes) {
    var seen = {};
    var html = '';
    for (var i = 0; i < nodes.length; i++) {
      var type = nodes[i].type || '未知';
      if (seen[type]) continue;
      seen[type] = true;
      html += '<span class="legend-item"><i class="legend-dot" style="background:' +
        colorFor(type) + '"></i>' + labelFor(type) + '</span>';
    }
    return html || '<span class="muted">暂无节点</span>';
  };

  window.Bencao.graph = graph;
})();
