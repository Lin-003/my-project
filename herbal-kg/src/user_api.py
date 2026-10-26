"""本草纲目用户端后端服务（零第三方依赖，标准库 http.server）。

启动：python user_api.py
监听：http://127.0.0.1:8010
"""
import json
import os
import re
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.services import data
from app.services.graph import GraphService
from app.agent import get_adapter

HOST = "127.0.0.1"
PORT = 8010
WEB_USER_DIR = os.path.join(ROOT, "web_user")
PAGES_DIR = os.path.join(ROOT, "药材图片待筛选")

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".json": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}


class ApiHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    graph = None
    adapter = None

    # ---------- 基础响应 ----------
    def _send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, code, content_type, body):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _detail(self, message):
        return {"detail": message}

    # ---------- 路由 ----------
    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            if path == "/" or path.startswith("/assets/"):
                self._serve_static(path)
            elif path.startswith("/api/"):
                self._route_api_get(path, parsed.query)
            else:
                self._send_json(404, self._detail("未找到资源"))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            traceback.print_exc()
            try:
                self._send_json(500, self._detail(str(exc)))
            except Exception:
                pass

    def do_POST(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            if path == "/api/agent/chat":
                self._handle_chat()
            else:
                self._send_json(404, self._detail("未找到资源"))
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            traceback.print_exc()
            try:
                self._send_json(500, self._detail(str(exc)))
            except Exception:
                pass

    def _route_api_get(self, path, query):
        if path == "/api/user/health":
            return self._health()
        if path == "/api/user/overview":
            return self._overview()
        if path == "/api/user/search":
            return self._search(query)
        if path == "/api/user/text/search":
            return self._text_search(query)
        if path == "/api/user/classics":
            return self._classics()
        if path.startswith("/api/user/classics/"):
            return self._classics_page(path)
        if path == "/api/user/recommend":
            return self._recommend(query)
        if path == "/api/agent/meta":
            return self._agent_meta()
        if path.startswith("/api/user/herbs/"):
            return self._herb(path, query)
        self._send_json(404, self._detail("未找到资源"))

    def _int_param(self, params, key, default):
        vals = params.get(key)
        if not vals:
            return default
        try:
            return int(vals[0])
        except (TypeError, ValueError):
            return None

    # ---------- 数据接口 ----------
    def _health(self):
        self._send_json(200, {
            "ok": True,
            "service": "bencao-user-api",
            "version": "0.1.0",
            "mode": self.graph.mode,
            "counts": {
                "herbs": len(data.HERBS),
                "graph_nodes": len(self.graph.nodes),
                "graph_edges": len(self.graph.edges),
            },
            "data": {
                "herbs_json": True,
                "source_text": True,
                "classics_pages": data.TOTAL_PAGES,
            },
        })

    def _overview(self):
        self._send_json(200, data.overview(graph_edges=len(self.graph.edges)))

    def _search(self, query):
        params = parse_qs(query)
        q = (params.get("q") or [""])[0]
        ben = (params.get("ben") or [""])[0] or None
        limit = self._int_param(params, "limit", 20)
        offset = self._int_param(params, "offset", 0)
        if limit is None or offset is None or limit < 1 or offset < 0:
            self._send_json(422, self._detail("limit/offset 必须为非负整数，limit≥1"))
            return
        self._send_json(200, data.search_herbs(q, ben, limit, offset))

    def _text_search(self, query):
        params = parse_qs(query)
        q = (params.get("q") or [""])[0]
        limit = self._int_param(params, "limit", 10)
        context = self._int_param(params, "context", 60)
        if limit is None or context is None or limit < 1 or context < 0:
            self._send_json(422, self._detail("limit/context 必须为非负整数，limit≥1"))
            return
        self._send_json(200, data.text_search(q, limit, context))

    def _herb(self, path, query):
        rest = path[len("/api/user/herbs/"):]
        subgraph = False
        if rest.endswith("/subgraph"):
            subgraph = True
            rest = rest[: -len("/subgraph")]
        name = rest.strip()
        if not name or name not in data.HERB_INDEX:
            self._send_json(404, self._detail(f"未找到药材「{name}」"))
            return
        if subgraph:
            self._herb_subgraph(name, query)
        else:
            self._send_json(200, data.herb_detail(name, self.graph))

    def _herb_subgraph(self, name, query):
        params = parse_qs(query)
        depth = self._int_param(params, "depth", 1)
        limit = self._int_param(params, "limit", 80)
        if depth not in (1, 2):
            self._send_json(422, self._detail("depth 仅支持 1 或 2"))
            return
        if limit is None or limit < 1:
            self._send_json(422, self._detail("limit 必须为正整数"))
            return
        self._send_json(200, self.graph.subgraph(name, depth=depth, limit=limit))

    def _classics(self):
        self._send_json(200, {"volumes": data.VOLUMES, "total_pages": data.TOTAL_PAGES})

    def _classics_page(self, path):
        m = re.match(r"^/api/user/classics/(vol\d+)/(\d+)\.jpg$", path)
        if not m:
            self._send_json(404, self._detail("未找到该页图"))
            return
        vol, page = m.group(1), int(m.group(2))
        file_path = os.path.join(PAGES_DIR, f"{vol}_page_{page:04d}.jpg")
        if not os.path.isfile(file_path):
            self._send_json(404, self._detail("未找到该页图"))
            return
        with open(file_path, "rb") as fh:
            body = fh.read()
        self._send_bytes(200, "image/jpeg", body)

    def _recommend(self, query):
        params = parse_qs(query)
        seen = (params.get("seen") or [""])[0]
        limit = self._int_param(params, "limit", 6)
        if limit is None or limit < 1:
            self._send_json(422, self._detail("limit 必须为正整数"))
            return
        self._send_json(200, data.recommend(seen, limit))

    def _agent_meta(self):
        adapter = self.adapter
        self._send_json(200, {
            "adapter": adapter.name,
            "model": adapter.model,
            "streaming": "sse",
            "ready": True,
            "hint": (
                "当前为知识图谱检索式占位智能体；配置环境变量后可切换真实大模型"
                if adapter.name == "mock" else "已接入大模型流式回答"
            ),
            "capabilities": ["herb_lookup", "text_search", "graph_path", "citation"],
        })

    # ---------- 智能体 SSE ----------
    def _handle_chat(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                self._send_json(422, self._detail("请求体必须是合法 JSON"))
                return
            messages = payload.get("messages")
            if not isinstance(messages, list) or not messages:
                self._send_json(422, self._detail("messages 不能为空"))
                return
            if (messages[-1].get("role") or "") != "user":
                self._send_json(422, self._detail("最后一条消息必须来自 user"))
                return
            session = {"messages": messages, "context": payload.get("context") or {}}
        except Exception as exc:
            self._send_json(422, self._detail(f"请求解析失败：{exc}"))
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Accel-Buffering", "no")
        self.close_connection = True
        self.end_headers()
        try:
            for event, payload_data in self.adapter.stream(session):
                self._write_sse(event, payload_data)
                if event in ("done", "error"):
                    break
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            traceback.print_exc()
            try:
                self._write_sse("error", {"code": "agent_error", "message": str(exc)})
            except Exception:
                pass

    def _write_sse(self, event, payload):
        line = f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
        self.wfile.write(line.encode("utf-8"))
        self.wfile.flush()

    # ---------- 静态文件 ----------
    def _serve_static(self, path):
        if not os.path.isdir(WEB_USER_DIR):
            self._send_json(503, self._detail("web_user/ 目录尚未就绪（前端并行开发中）"))
            return
        if path == "/":
            index = os.path.join(WEB_USER_DIR, "index.html")
            if not os.path.isfile(index):
                self._send_json(503, self._detail("index.html 尚未就绪"))
                return
            with open(index, "rb") as fh:
                body = fh.read()
            self._send_bytes(200, "text/html; charset=utf-8", body)
            return
        rel = path[len("/assets/"):]
        if not rel or ".." in rel.split("/"):
            self._send_json(404, self._detail("未找到资源"))
            return
        assets_dir = os.path.join(WEB_USER_DIR, "assets")
        file_path = os.path.normpath(os.path.join(assets_dir, rel))
        if not file_path.startswith(os.path.normpath(assets_dir)):
            self._send_json(404, self._detail("未找到资源"))
            return
        if not os.path.isfile(file_path):
            self._send_json(404, self._detail("未找到资源"))
            return
        ext = os.path.splitext(file_path)[1].lower()
        with open(file_path, "rb") as fh:
            body = fh.read()
        self._send_bytes(200, CONTENT_TYPES.get(ext, "application/octet-stream"), body)


def main():
    print("本草纲目用户端后端启动中…", flush=True)
    data.load_all()
    graph = GraphService()
    adapter = get_adapter()
    ApiHandler.graph = graph
    ApiHandler.adapter = adapter
    print(
        f"[bencao-user-api] 数据就绪：herbs={len(data.HERBS)} "
        f"text_chars={len(data.TEXT)} pages={data.TOTAL_PAGES}",
        flush=True,
    )
    print(
        f"[bencao-user-api] 图谱通道：{graph.mode} "
        f"(nodes={len(graph.nodes)}, edges={len(graph.edges)})",
        flush=True,
    )
    print(f"[bencao-user-api] 智能体：{adapter.name} / {adapter.model}", flush=True)
    print(f"[bencao-user-api] 监听 http://{HOST}:{PORT}", flush=True)
    server = ThreadingHTTPServer((HOST, PORT), ApiHandler)
    server.daemon_threads = True
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
