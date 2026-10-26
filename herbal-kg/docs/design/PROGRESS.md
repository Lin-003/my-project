# 任务暂停点（断点续做说明）

> **状态：任务已完成（2026-10-19）。本文件保留为历史断点记录。**
> 最终验收结论见 `docs/DELIVERY.md`：38/38 断言通过，缺陷 A/B 已修复并独立复验。
> 更新于暂停时刻（2026-10-19 15:4x，会话 session-b44d97b8）。
> **恢复时先读本文件**，再按「恢复步骤」继续，不要从头重做。

## 0. 一句话现状

用户端（`本草纲目 · 本草知识门户`）**前端已完成并验收通过**；**后端接口层已完成并验收通过**；卡在**内容质量修正**（mock 智能体回答不成句、原文检索命中落在目录区），后端修正在进行中被暂停。

## 1. 绝对路径（运行位置）

| 项 | 位置 |
| --- | --- |
| 项目根 | `C:\Users\ASUS\OneDrive\桌面\bencao` |
| 用户端后端 | `user_api.py` + `app/`（`app/services/data.py`、`app/services/graph.py`、`app/agent/__init__.py`） |
| 用户端前端 | `web_user/index.html` + `web_user/assets/{api,graph,agent,app}.js` + `styles.css` |
| 契约（冻结） | `docs/api_user_contract.md` |
| 计划与决策记录 | `docs/user_site_plan.md` |
| 用户文档 | `docs/README_USER.md` |
| 临时产物（可删） | `_thesis_tmp/`（论文提取文本 `thesis.txt`、基准脚本 `bench_datasets.py`、探针 `probe.cypher`） |
| 研究工作台（**禁止改动**） | `api.py` + `web/`（FastAPI，8000 端口） |

## 2. 运行方式

```powershell
cd C:\Users\ASUS\OneDrive\桌面\bencao
python user_api.py          # 用户端，http://127.0.0.1:8010（零第三方依赖）
```

- Python：`C:\Users\ASUS\AppData\Local\Programs\Python\Python312\python.exe`（3.12.6）
- Neo4j：Neo4j Desktop 实例已在跑，`http://127.0.0.1:7474` / `bolt://127.0.0.1:7687`，用户 `neo4j`，密码 `bencao123`，库 `neo4j`
- 后端通过 Neo4j 内置 **HTTP Query API**（`/db/neo4j/query/v2`）访问图库，零驱动依赖；连不上自动回退 JSON

## 3. 已完成的验收（有证据，勿重做）

- 前端：`node --check` 4/4 通过；无外链/`eval`/`document.write`；静态资源全 200；11 个 fetch URL 与契约逐条一致；六视图路由齐全
- 后端接口层（10 项全过）：
  - `/api/user/health` → `{"mode":"neo4j","counts":{"herbs":1601,"graph_nodes":8366,"graph_edges":22133}}`
  - `/api/user/overview` → metrics/bens/featured 正常
  - `/api/user/search?q=甘草` → total 175，字段齐
  - `/api/user/herbs/何首乌` → sections 齐（该条无「修治」栏目）
  - `/api/user/herbs/何首乌/subgraph` → `mode:neo4j`，节点正常
  - `/api/user/text/search?q=疟疾` → 89 命中，含 line/snippet/matches
  - `/api/user/classics` → 110 页；`/api/user/classics/vol1/7.jpg` → 200 image/jpeg 848KB
  - `/api/user/recommend?seen=甘草` → 可解释理由
  - `/api/agent/meta` → `adapter: mock`
  - `POST /api/agent/chat` → `text/event-stream`，事件序 `meta→refs→32×delta→done`，698 ms
  - 未知药材 → 404 正确
- 图谱离线解析（我独立复验）：`nodes=8366, edges=22133`，类型 `MENTIONED_IN 6715 / HAS_FORMULA 5534 / CITED_BY 4464 / BELONGS_TO 1601 / HAS_PROPERTY 1022 / HAS_ALIAS 829 / HAS_INDICATION 686 / HAS_ORIGIN 614 / HAS_HARVEST 558 / HAS_PROCESSING 79 / HAS_PART 30 / HAS_MERIDIAN 1`

## 4. 未完成的两项（恢复后从这里继续）

### 缺陷 A：mock 智能体回答是原文碎片拼接，不成句
实测回答：`何首乌 乌须石） 火 （茺蔚 ） 露葵（葵菜 ） 益明（茺蔚 地肤） 千 金藤 （解毒…〔3〕`
要求：按意图取结构化栏目组织成句（炮制→`修治`，主治→`主治`，性味→`气味`，别名→`释名`，方剂→`附方`，"能治X的药"→遍历 1601 条 `主治` 反向检索列 6–10 个药名+卷次），末尾加免责声明，delta 按 8–24 字块。

### 缺陷 B：原文检索命中落在序例/目录区
实测 `text/search?q=何首乌` 命中 `line 85`、`line 554`（目录/异名索引），而非「草部第十八卷 草之七」正文。
要求：含 `【气味】【主治】【修治】【释名】【附方】【集解】【发明】` 标记的行优先；纯目录行（多书名号/别名索引）降权或跳过；`snippet` ≤60 字且 `matches` 偏移对应。

## 5. 已核实的事实依据（供修正参考，勿再猜）

- `何首乌` 记录字段：`name/category/source/释名/集解/气味/附方` —— **没有 `修治`、没有独立 `主治`**（主治混在 `气味` 字段文本里，形如 `…【主治】瘰 ，消痈肿…`）
- 全书有 `修治` 栏目 **146 条**（例：白垩、自然铜、铅、密陀僧…）
- `主治` 字段含「疟疾」的药材 **19 条**（密陀僧、雄黄、砒石、黄耆、白豆蔻、半边莲、蚤休、烧酒、翻白草、蜘蛛…）
- 数据规模：`本草纲目.json` 1601 条；原文 `本草纲目_完整清洗版.txt` 1,852,378 字符
- 性能实测：JSON 加载 58.8 ms；原文加载 15.1 ms；检索 0.1–1.3 ms；cypher 解析 ~318 ms / 16 MB；**逐字符 enumerate 建行索引 2 秒（禁用）**，行号用 `text.count('\n',0,offset)`

## 6. 恢复步骤

1. 读本文件 + `docs/api_user_contract.md`。
2. 检查后端是否残留半成品：`python -c "import ast;ast.parse(open('user_api.py',encoding='utf-8').read())"`，再看 `app/agent/__init__.py` 与 `app/services/data.py` 的 mtime 是否晚于 15:30（暂停前子代理正在改）。
3. 重新派发后端子代理（任务书见第 4 节 A/B 两项 + 第 5 节事实），或直接续用原会话。
4. 回归验收：`POST /api/agent/chat` 问「李时珍如何论述何首乌的炮制方法？」（要求 ≥80 字、成句、含修治/炮制原文）、问「治疗疟疾的本草有哪些？」（≥5 个药名+卷次）；`GET /api/user/text/search?q=何首乌`（line 落正文区）。
5. 两项过后写交付说明（把第 3 节的实测数字写进去），任务完成。

## 7. 暂停时的真实状态（已实测）

- 后端子代理 `235bf59c` 被**主动中断**，其所有文件 mtime ≤ `15:30:29`，说明中断发生在**开始改修正之前**：代码 = 我已验收通过的版本，**不是半成品**。
- 中断后复验：`user_api.py`/`data.py`/`graph.py`/`agent/__init__.py` 语法全 exit=0；起服务 `health` → `{"mode":"neo4j","counts":{"herbs":1601,"graph_nodes":8366,"graph_edges":22133}}`，`/` → 200。
- **当前 8010 服务仍在后台运行**（作业 `pwsh-106`），可直接打开 `http://127.0.0.1:8010` 看界面；离开本会话后需重新 `python user_api.py`。
- 未决风险：
  - 浏览器级视觉验证始终未做（沙箱无浏览器）：前端只做到语法/静态/字段一致性级验证。
  - 本机外网不可达，将来接真实大模型需先解决网络。
  - 缺陷 A/B 未修（见第 4 节），智能体回答质量与原文检索定位仍不合格。
