# 用户端 API 契约 v1（冻结）

> 本文件由调度者冻结，后端与前端并行开发时**以本文件为准**。任何一方需要改契约，先改这里再改代码。
> 服务基址：`http://127.0.0.1:8010`。同源前端在 `/`（`web_user/` 静态挂载），API 前缀 `/api/`。
> 后端实现：`user_api.py` + `app/`（**Python 标准库 `http.server`，零第三方依赖**；启动 `python user_api.py`）。前端：`web_user/`（原生 HTML/CSS/JS，零构建零 CDN）。

## 0. 数据事实（已核实，双方都按此假设）

| 事实 | 值 |
| --- | --- |
| 药材结构化数据 | `本草纲目.json`，1601 条，`list[dict]` |
| 字段 | `name`(1601) `category`(1601) `气味`(1601) `source`(1581) `主治`(1488) `集解`(1182) `释名`(1161) `附方`(808) `property_completion`(757) `发明`(577) `校正`(232) `修治`(146) `附录`(133) `正误`(62) + 少量异形键 |
| 卷次出处 | 嵌在 `category` 里，形如 `草部第十三卷 草之二`、`土部第七卷`、`服器部第三十八卷 服器之X` |
| 原文全文 | `本草纲目_完整清洗版.txt`，1,852,378 字符 / 37,398 行，含 `【气味】`(2019)、`释名`(1331)、`附方`(1352) 等标记；**无**“卷X”独立行 |
| 图谱导出 | `kg_gold.cypher`，UTF-8，8379 条 `MERGE/CREATE` 语句（`;` 结尾）。节点标签与数量见下 |
| 页图素材 | `药材图片待筛选/`，111 张 `vol1_page_0007.jpg` … 形如 `{vol}_page_{4位页码}.jpg` |
| Neo4j | Desktop 实例 `dbms-c27dc4af…`（Enterprise 2026.05.0）**已运行**：127.0.0.1:7474 / :7687，用户 `neo4j`，密码 `bencao123`，库 `neo4j`。图谱**已导入**：节点 8993+，关系 23888，`Herb` 1690 个，标签含 `Herb/Formula/Book/Alias/Category/Indication/Meridian/Origin/Part/Harvest/ProcessingMethod/Person/Property/ClassicalText/Conflict/Drug/Pattern/Acupoint` |
| Neo4j 访问方式 | 本机**无外网**，装不了 `neo4j` Python 驱动 → 用标准库 HTTP：`POST http://127.0.0.1:7474/db/neo4j/query/v2`，Basic 认证，body `{"statement": "...", "parameters": {}}`，响应 `{"data": {"fields": [...], "values": [[...]]}}`。已实测可用 |
| 后端运行时 | **本机无 fastapi/uvicorn 且无网络安装**（系统 Python 3.12.6 / .venv / 捆绑 Python 均无 fastapi）。→ 用户端后端用 **Python 标准库 `http.server`** 实现，零第三方依赖，`python user_api.py` 即可跑；结构上保留 FastAPI 化迁移可能 |
| 研究工作台 | `api.py` + `web/`(端口 8000) **不得修改**；用户端完全独立 |

图谱节点（来自 cypher 统计）：`Herb`1601 `Formula`3978 `Book`1203 `Alias`353 `Origin`476 `Indication`182 `Category`/`Meridian`/`Property`/`Part`/`Harvest`/`ProcessingMethod`/`Person`(待统计)
关系类型：`BELONGS_TO`(1601) `HAS_PROPERTY`(1022) `HAS_ALIAS`(829) `HAS_INDICATION`(686) `HAS_ORIGIN`(614) `HAS_HARVEST`(558) `HAS_FORMULA`(5534) `MENTIONED_IN`(6715) `CITED_BY`(4464)

## 1. 通用约定

- 全部 `GET` 返回 JSON；`/api/agent/chat` 返回 SSE。
- 缺失资源 → `404 {"detail": "..."}`；参数非法 → `422`。
- 中文原样返回（`application/json`，UTF-8，不转义）。
- 时间/耗时字段用数字（毫秒）。
- 任何接口都**不得**因 Neo4j 不可用而 5xx：图相关接口自动回退 JSON 离线数据，并在响应里带 `mode` 字段。

## 2. 端点

### GET /api/user/health
```json
{"ok": true, "service": "bencao-user-api", "version": "0.1.0",
 "mode": "neo4j",            // "neo4j" | "json" —— 当前图数据源
 "counts": {"herbs": 1601, "graph_nodes": 0, "graph_edges": 0},
 "data": {"herbs_json": true, "source_text": true, "classics_pages": 111}}
```

### GET /api/user/overview
```json
{"title": "本草纲目 · 本草知识门户",
 "metrics": {"herbs": 1601, "categories": 60, "bens": 16, "formulas": 808, "relations": 0, "text_chars": 1852378},
 "bens": [{"name": "草部", "count": 521, "volumes": ["第十三卷", "第十五卷"]}],
 "featured": [{"name": "甘草", "category": "草部第十二卷 草之一", "excerpt": "……"}],
 "starter_questions": ["李时珍如何论述何首乌的炮制方法？", "治疗疟疾的本草有哪些？"]}
```
- `bens` 由 `category` 前缀切出（`草部`/`水部`/`火部`/`土部`/`金石部`/`石部`/`谷部`/`菜部`/`果部`/`木部`/`服器部`/`虫部`/`鳞部`/`介部`/`禽部`/`兽部`/`人部`）。
- `starter_questions` 固定 5 条，供智能体引导使用。

### GET /api/user/search?q=&ben=&limit=20&offset=0
```json
{"total": 12, "mode": "json", "items": [{
  "name": "何首乌", "category": "草部第十八卷 草之七",
  "ben": "草部", "volume": "第十八卷", "source": "开宝",
  "property": "苦、涩，微温，无毒。",
  "indication_excerpt": "……", "has_formula": true,
  "matched": ["name", "主治"]}]}
```
- `q` 空 → 返回该部/全部（按名称排序）。
- 匹配范围：`name`、`释名`、`气味`、`主治`、`附方`、`集解`；`matched` 标明命中字段。

### GET /api/user/herbs/{name}
```json
{"name": "何首乌", "category": "草部第十八卷 草之七", "ben": "草部", "volume": "第十八卷", "source": "开宝",
 "sections": [{"key": "释名", "title": "释名", "text": "……"}],
 "origin_quotes": [{"line": 10234, "chapter": "草部第十八卷 草之七", "text": "何首乌……", "matches": [[3, 6]]}],
 "stats": {"chars": 1234, "formulas": 12, "sections": 7},
 "neighbors": [{"name": "牛膝", "category": "草部第十七卷 草之六"}],
 "graph": {"mode": "json", "nodes": [{"id": "herb:何首乌", "label": "何首乌", "type": "Herb"}],
           "edges": [{"source": "herb:何首乌", "target": "prop:苦、涩，微温", "type": "HAS_PROPERTY", "label": "性味"}]},
 "related": [{"name": "牛膝", "reason": "同部（草部）"}],
 "illustration": {"url": "/api/user/classics/vol1/7.jpg", "note": "金陵版书影（示例页）"}}
```
- `sections` 只含有内容的栏目，顺序固定：`释名 集解 正误 校正 修治 气味 主治 发明 附方 附录 property_completion`。
- `origin_quotes` 最多 3 条，来自原文 txt 的命中片段，`line` 为 1 基行号，`matches` 为片段内 `[start,end)` 高亮区间（相对 `text`）。
- `graph` 为 1 跳子图，节点 id 前缀约定：`herb:` `prop:` `ind:` `formula:` `alias:` `origin:` `meridian:` `book:`。
- 找不到药材 → 404。

### GET /api/user/herbs/{name}/subgraph?depth=1|2&limit=80
```json
{"mode": "json", "name": "何首乌", "depth": 2, "truncated": false,
 "nodes": [{"id": "herb:何首乌", "label": "何首乌", "type": "Herb", "focus": true}],
 "edges": [{"source": "herb:何首乌", "target": "formula:七宝美髯丹", "type": "HAS_FORMULA", "label": "附方"}]}
```
- `limit` 超出时截断并置 `truncated: true`。

### GET /api/user/text/search?q=&limit=10&context=60
```json
{"total": 27, "items": [{"line": 10234, "chapter": "草部第十八卷 草之七",
  "snippet": "…何首乌，苦、涩，微温…", "matches": [[12, 15]],
  "herb": "何首乌", "score": 1.0}]}
```
- `context` 为片段左右各取多少字符；`snippet` 前后可加 `…`。
- `chapter`：由最近的已知条目（`name` 在 1601 条中）反推其 `category`；无法判定则为 `""`。
- `herb`：该行最可能对应的药材名，没有则 `null`。

### GET /api/user/classics
```json
{"volumes": [{"id": "vol1", "title": "卷一至卷二十五", "pages": [{"page": 7, "image_url": "/api/user/classics/vol1/7.jpg", "herb": null}]}],
 "total_pages": 111}
```

### GET /api/user/classics/{volume}/{page}.jpg
返回 `image/jpeg`。文件来自 `药材图片待筛选/{volume}_page_{page:04d}.jpg`；不存在 → 404。

### GET /api/user/recommend?seen=甘草,黄芪&limit=6
```json
{"items": [{"name": "人参", "reason": "与「甘草」同部（草部）", "category": "草部第十二卷 草之一"}]}
```
- `seen` 为前端 localStorage 里最近浏览的名称（逗号分隔，可为空 → 返回精选）。
- 推荐必须是**可解释**的（`reason` 用中文说明依据：同部 / 同气味词 / 有附方 / 原文共现）。

### GET /api/agent/meta
```json
{"adapter": "mock", "model": "bencao-graph-retriever", "streaming": "sse",
 "ready": true, "hint": "当前为知识图谱检索式占位智能体；配置环境变量后可切换真实大模型",
 "capabilities": ["herb_lookup", "text_search", "graph_path", "citation"]}
```

### POST /api/agent/chat → text/event-stream
请求：
```json
{"messages": [{"role": "user", "content": "李时珍如何论述何首乌的炮制方法？"}],
 "context": {"herb": "何首乌"}}
```
响应（SSE，事件名 + `data:` 单行 JSON）：
```
event: meta
data: {"adapter":"mock","model":"bencao-graph-retriever"}

event: refs
data: [{"type":"herb","name":"何首乌"},{"type":"text","line":10234,"herb":"何首乌","snippet":"…"}]

event: delta
data: {"text":"何首乌"}

event: done
data: {"elapsed_ms": 820, "refs": 2}
```
- 必须：先 `meta` → `refs`（可为空数组）→ 若干 `delta` → `done`；异常时 `event: error` + `{"code","message"}` 后结束。
- 响应头：`Content-Type: text/event-stream; charset=utf-8`、`Cache-Control: no-cache`、`X-Accel-Buffering: no`。
- 空 `messages` → 422。`messages[-1].role` 必须为 `user`。
- **adapter 可插拔**：`app/agent/__init__.py` 暴露 `get_adapter()`，实现 `stream(session) -> AsyncIterator[tuple[event, dict]]`。默认 `mock`；当环境变量 `BENCAO_LLM_BASE_URL` + `BENCAO_LLM_API_KEY` + `BENCAO_LLM_MODEL` 齐备时启用 `llm` adapter（OpenAI 兼容 `/chat/completions`，`stream=true`），未配置绝不伪造回答。

## 3. 前端要求（`web_user/`）

- 零构建：只有 `index.html` + `assets/*.css|js`，**不用**任何 CDN / npm 包 / 框架。
- 路由用 hash：`#/home` `#/search?q=` `#/herb/<name>` `#/graph/<name>` `#/classics` `#/me`。
- 智能体面板：右下角常驻悬浮，可折叠；发送用 `fetch` + `ReadableStream` 手工解析 SSE（EventSource 不支持 POST）。
- 数据可视化：关系图用 SVG 手写力导向/环形布局，不引第三方库。
- 本地存储：收藏 `bencao:favorites`、笔记 `bencao:notes`、历史 `bencao:history`（≤50 条）。
- 风格：宣纸底 `#f6f1e7`、墨绿 `#173c36`、朱砂 `#9c3a2a`；竖排感标题用衬线体（`Songti SC`, `STSong`, `serif`）。
- 无障碍：键盘可达、`aria-label`、焦点可见；窄屏（≤720px）单列。
- 交付自检：浏览器控制台零报错；每视图有 loading / empty / error 三态。
