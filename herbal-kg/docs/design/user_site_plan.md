# 本草纲目 · 用户端（知识门户）实施计划与决策记录

## 1. 决策记录（访谈已收敛，2026-10-19）

| # | 决策点 | 结论 | 依据 |
| --- | --- | --- | --- |
| D1 | 交付形态 | 可运行前后端原型 | 用户选择 |
| D2 | 前端栈 | 原生 HTML/CSS/JS 零构建（非 Vue/React） | 本机无外网装依赖 |
| D3 | 功能范围 | 药材检索+详情溯源、图谱可视化、原文全文检索高亮；其余列为占位 | 用户多选 |
| D4 | 智能体 | 对话 UI + 后端 `/api/agent/chat` SSE 骨架 + 可插拔 adapter（mock 图谱检索式占位回答） | 用户选择 |
| D5 | 共存 | 新增独立用户端；`web/`+`api.py` 研究台不动 | 用户选择 |
| D6 | 数据后端 | 双通道：JSON 离线（默认回退）+ Neo4j HTTP Query API | 用户要求跑 Neo4j；无驱动可用 |
| D7 | 运行时 | **标准库 `http.server` 替代 FastAPI**（本机无 fastapi/uvicorn 且无网络） | 环境事实，D2 的连带调整 |

## 2. 环境事实

- Neo4j Desktop 实例已运行：`bolt://127.0.0.1:7687`、`http://127.0.0.1:7474`，`neo4j/bencao123`，库 `neo4j`，KG 已导入（Herb 1690、关系 23888、节点 8993+）。
- HTTP Query API（POST `/db/neo4j/query/v2`）实测可用，零依赖。
- Python：系统 `C:\Users\ASUS\AppData\Local\Programs\Python\Python312\python.exe`（3.12.6），无 fastapi。
- 外网不可达；`.venv` 为空；捆绑 Python 无 fastapi。

## 3. 任务书

| 任务 | 负责人 | 边界 | 状态 |
| --- | --- | --- | --- |
| S1 后端 `user_api.py` + `app/`（services + agent + stdlib HTTP） | 子代理 A | 只写 `user_api.py`、`app/**` | 派发中 |
| S2 前端 `web_user/`（六视图 + 智能体面板 + SVG 图谱） | 子代理 B | 只写 `web_user/**` | 派发中 |
| S3 验收（冒烟接口+页面+智能体） | 调度者 | 只读+运行 | 待办 |
| S4 文档 `README_USER.md`、运行说明、交付报告 | 调度者 | `docs/`、根 README | 待办 |

接口契约：`docs/api_user_contract.md`（已冻结）。

## 4. 启动方式（目标）

```powershell
python user_api.py            # 127.0.0.1:8010，服务 web_user/ + /api/**
# 研究工作台不变：python -m uvicorn api:app --port 8000（如本机装好依赖）
```
