# 交付说明（验收结论）

> 验收时间：2026-10-19　验收者：调度 Agent（独立复跑，非采信子代理自述）
> 验收工具：`_thesis_tmp/smoke_user.py`（38 项断言，可重复执行）

## 一、结论

**用户端已可运行、可演示，38/38 项断言全部通过。**

```powershell
cd C:\Users\ASUS\OneDrive\桌面\bencao
python user_api.py
```
浏览器打开 `http://127.0.0.1:8010`（零第三方依赖，只需 Python 3.10+）。

## 二、交付物

| 文件/目录 | 说明 |
| --- | --- |
| `user_api.py` | 用户端后端入口（标准库 `http.server`，端口 8010） |
| `app/services/data.py` | 药材/原文检索层（正文区锚定、目录行识别、打分排序） |
| `app/services/graph.py` | 图谱双通道（Neo4j HTTP Query API / cypher 离线解析） |
| `app/agent/__init__.py` | 智能体可插拔 adapter（`mock` 默认 / `llm` 预留） |
| `web_user/index.html` + `web_user/assets/{api,graph,agent,app}.js` + `styles.css` | 前端六视图 + 智能体悬浮面板（零构建零 CDN） |
| `docs/api_user_contract.md` | 冻结的 API 契约 v1 |
| `docs/README_USER.md` | 使用说明（功能、启动、接模型、接口清单） |
| `docs/user_site_plan.md` | 决策记录与任务书 |
| `docs/PROGRESS.md` | 断点续做记录 |

未经改动（保持原样）：`api.py`、`web/`（研究工作台）、所有根目录数据文件。

## 三、验收结果（38 项断言，全绿）

| 分组 | 结果 |
| --- | --- |
| 端点可用性 | `health / overview / search / herbs{何首乌,甘草,人参} / subgraph / text.search / classics / 页图 / recommend / agent.meta` 均 200；未知药材 404；空 messages 422 |
| 图数据 | `mode=neo4j`，`graph_nodes=8366`、`graph_edges=22133`（与调度者独立解析 cypher 的结果一致） |
| 原文溯源 | `q=疟疾` total 89；`q=何首乌` total 62，**top 命中落在正文区 line 14674/14685/14672**（修复前是 85/554 的目录行） |
| 高亮合法性 | 每条 `matches` 的 `[start,end)` 切片实测等于查询词，`snippet ≤ 58` 字 |
| 智能体（缺陷修复） | 问「李时珍如何论述何首乌的炮制方法？」→ 175 字成句回答，引【修治】原文（refs 指向 line 14680）；问「治疗疟疾的本草有哪些？」→ 311 字，列 10 个药名+卷次 |
| SSE 协议 | `Content-Type: text/event-stream`，事件序 `meta→refs→delta×N→done`，`Cache-Control`/`X-Accel-Buffering` 头齐 |
| 质量红线 | 回答含固定免责声明「以上为古籍原文摘录与结构化摘要，不作诊疗建议。」；无连续书名号堆叠 |

## 四、实测性能（本机，真实请求）

| 端点 | min / 中位 / max（ms） |
| --- | --- |
| `/api/user/health` | 0.7 / 1.1 / 25.9 |
| `/api/user/overview` | 5.6 / 6.4 / 29.9 |
| `/api/user/search?q=甘草` | 3.4 / 5.7 / 23.0 |
| `/api/user/herbs/何首乌` | 34.7 / 51.5 / 58.6 |
| `/api/user/herbs/甘草`（117 节点） | 57.8 / 79.5 / 130.2 |
| `/api/user/herbs/何首乌/subgraph?depth=2` | 163.7 / 170.8 / 421.3 |
| `/api/user/text/search?q=疟疾` | 2.5 / 3.9 / 26.8 |
| 智能体一问一答（含流式输出） | 277 ms |

数据装载（进程启动一次性）：`本草纲目.json` 58.8 ms；原文 `本草纲目_完整清洗版.txt` 15.1 ms；`kg_gold.cypher` 离线解析 ~318 ms / 16 MB。
子图接口明显慢于其它接口（170 ms 中位），因其每次走 Neo4j HTTP 往返；Neo4j 不可用时自动回退 JSON 内存图，反而更快（<20 ms）。

## 五、智能体空位（本次交付的核心预留）

- 前端：右下角常驻可折叠对话面板，全站可用；流式逐字上屏；回答附「药材 / 原文 L行号」可点击引用。
- 后端：`POST /api/agent/chat`（SSE）。`GET /api/agent/meta` 报告当前适配器。
- 默认 `mock`：不调大模型，用「意图识别 → 结构化栏目（修治/主治/气味/释名/附方/归经）→ 反向检索」生成带引用回答，**已能演示完整链路**。
- 接真实大模型（OpenAI 兼容，如 DeepSeek/Qwen/vLLM）：设 `BENCAO_LLM_BASE_URL` / `BENCAO_LLM_API_KEY` / `BENCAO_LLM_MODEL` 三个环境变量，前端与接口零改动；三者不全时自动回退 `mock`，**不伪造大模型回答**。

## 六、已知限制（如实记录）

1. **浏览器级视觉验证未做**：本会话环境无浏览器，前端只做到语法（`node --check` 全通过）、静态资源 200、字段与后端响应逐项对齐这一级；页面观感与交互需你本机打开确认。
2. `扁豆` 不在 1601 条数据内（只有「白扁豆」），此类提问走原文兜底，属**数据缺条**而非检索错误。
3. 原始数据存在缺字（如「瘰 ，」「寇宗 曰」），摘录原样保留，未做字面修补。
4. 本机外网不可达：如需真实大模型或多模态图像检索，需先解决网络。
5. Neo4j 账号密码当前以默认值写在代码/契约（`neo4j/bencao123`），可用环境变量覆盖；**不要在公网部署时沿用**。
6. 服务无鉴权，仅适合 `127.0.0.1` 本地使用。

## 七、下一步可做（对应研究方案里尚未落地的部分）

- 图像检索（以图搜药）：`/api/user/classics/*.jpg` 与 `药材图片待筛选/` 已就位，缺 CLIP/ResNet 特征与向量检索——本机无外网装不了 torch 视觉栈。
- 账号体系（收藏/笔记/历史跨设备）：当前是浏览器 localStorage。
- 前端迁移 Vue/React + TS（方案书所写）：当前为满足「零依赖可跑」用原生实现。
- Neo4j 全量对齐：库内 Herb 1690 条与 JSON 1601 条存在差集，可做一次实体对齐核对。
