# 本草纲目 · 用户端（知识门户）运行说明

## 一、这是什么

面向《本草纲目》的**智能搜索与知识服务平台用户端**，对应研究方案中“应用的开发 / 搜索引擎的前端开发”：
药材检索与条目溯源、知识图谱可视化、古籍原文全文检索、古籍页图浏览，以及一个**可对话智能体的预留空位**（当前为图谱检索式占位回答，接真实大模型只改配置）。

与研究侧“知识工作台”（`api.py` + `web/`，面向数据标注与冲突审阅）**完全独立、互不影响**。

## 二、启动（零依赖，仅需 Python 3.10+）

```powershell
cd 项目根目录
python user_api.py
```

浏览器打开 `http://127.0.0.1:8010`。

- 用户端只依赖 Python 标准库：**不需要** fastapi、uvicorn，也不需要联网安装任何包。
- 研究工作台如需启动：`python -m uvicorn api:app --host 127.0.0.1 --port 8000`（需另行安装其依赖）。

## 三、功能

| 视图 | hash 路由 | 说明 |
| --- | --- | --- |
| 首页 | `#/home` | 部类总览、精选条目、智能体引导问题 |
| 检索 | `#/search` | 药材名称/栏目关键词 + 部类筛选 |
| 条目详情 | `#/herb/<名>` | 释名/集解/气味/主治/附方等栏目、原文出处高亮、1 跳子图、收藏笔记 |
| 图谱 | `#/graph/<名>` | 药材—性味—归经—主治—附方关系图，深度 1/2 可切换 |
| 原文 | `#/classics` | 古籍页图浏览 + 原文全文检索命中高亮 |
| 我的 | `#/me` | 收藏 / 笔记 / 浏览历史（浏览器本地存储） |

智能体：**右下角悬浮对话面板**，全站可用；回答附“药材 / 原文行号”引用，可点击跳转。

## 四、智能体接入（预留空位）

对话后端接口：`POST /api/agent/chat`（SSE 流式）。

默认 `mock` adapter：不调任何大模型，用「问题中的药材名 → 条目详情/子图/原文检索 → 拼装带引用回答」回答，用于演示界面与链路。

切换真实大模型（OpenAI 兼容接口，如 DeepSeek / Qwen / 本地 vLLM），启动前设置三个环境变量即可，代码零改动：

```powershell
$env:BENCAO_LLM_BASE_URL = "https://api.example.com/v1"
$env:BENCAO_LLM_API_KEY  = "sk-..."
$env:BENCAO_LLM_MODEL    = "your-model"
python user_api.py
```

三个变量不全时自动回退 `mock`，绝不伪造大模型回答。

## 五、数据层（双通道）

1. **JSON 离线层（默认回退）**：`本草纲目.json`（1601 条）+ `本草纲目_完整清洗版.txt`（原文全文）+ `kg_gold.cypher` 离线解析为图。
2. **Neo4j 层（可选启用）**：已检测到本机 Neo4j Desktop 实例（`127.0.0.1:7474/7687`，库 `neo4j`，图谱已导入 1690 个 Herb / 23888 条关系）。后端启动时自动探测：可连则 `health.mode=neo4j`，否则自动回退 `json`。因本机无法安装 `neo4j` 驱动，图查询走 Neo4j 内置 **HTTP Query API**（`/db/neo4j/query/v2`），零依赖。

连接参数可用环境变量覆盖：`BENCAO_NEO4J_URL`、`BENCAO_NEO4J_USER`、`BENCAO_NEO4J_PASSWORD`、`BENCAO_NEO4J_DATABASE`（默认 `http://127.0.0.1:7474/db/neo4j/query/v2`、`neo4j`、`bencao123`、`neo4j`）。

## 六、接口清单

以 `docs/api_user_contract.md` 为准。摘要：

| 方法 | 路径 | 功能 |
| --- | --- | --- |
| GET | `/api/user/health` | 服务状态 + 图数据源模式 |
| GET | `/api/user/overview` | 首页总览 |
| GET | `/api/user/search` | 药材检索 |
| GET | `/api/user/herbs/{name}` | 条目详情 + 溯源 + 1 跳子图 |
| GET | `/api/user/herbs/{name}/subgraph` | 子图（深度 1/2） |
| GET | `/api/user/text/search` | 原文全文检索 |
| GET | `/api/user/classics` | 古籍页图清单 |
| GET | `/api/user/classics/{vol}/{page}.jpg` | 页图文件 |
| GET | `/api/user/recommend` | 可解释推荐 |
| GET | `/api/agent/meta` | 当前智能体适配器 |
| POST | `/api/agent/chat` | 智能体对话（SSE） |

## 七、数据出处与免责

所有条目标注 `category`（卷次）与 `source`（如“拾遗”“纲目”）；原文检索命中附行号。系统用于文献研究辅助，**不对古籍记载作医学诊断或疗效判断**。
