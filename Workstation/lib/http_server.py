"""DshOS Workstation · 轻量 HTTP 服务器（标准库，路由装饰器 + 静态文件）。"""
import os
import re
import json
import gzip
import mimetypes
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler


class HTTPError(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message
        super().__init__(message)


class Request:
    def __init__(self, method, path, params, headers, body, client_ip):
        self.method, self.path, self.params = method, path, params
        self.headers, self._body, self.client_ip = headers, body, client_ip

    def query(self):
        return self.params

    def get(self, key, default=None):
        return self.params.get(key, default)

    def json(self):
        try:
            return json.loads(self._body) if self._body else {}
        except Exception:
            return {}

    def text(self):
        return self._body.decode("utf-8", "replace") if isinstance(self._body, bytes) else (self._body or "")

    def token(self):
        h = self.headers.get("Authorization", "")
        return h[7:] if h.startswith("Bearer ") else ""


class Response:
    def __init__(self, body, status=200, headers=None, content_type="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.body = body or b""
        self.status = status
        self.headers = headers or {}
        self.headers.setdefault("Content-Type", content_type)

    @classmethod
    def json(cls, data, status=200):
        return cls(data, status)

    @classmethod
    def file(cls, path, content_type=None):
        if not os.path.isfile(path):
            raise HTTPError(404, "not found")
        ct = content_type or mimetypes.guess_type(path)[0] or "application/octet-stream"
        return cls(open(path, "rb").read(), 200, content_type=ct)


class HTTPApp:
    def __init__(self, name="DshOS", log=None):
        self.name = name
        self.log = log
        self.routes = []
        self.errors = {}
        self.statics = []

    def route(self, path, methods=None):
        methods = methods or ["GET"]
        def deco(func):
            self.routes.append((path, methods, func))
            return func
        return deco

    def get(self, p, **kw): return self.route(p, ["GET"])
    def post(self, p, **kw): return self.route(p, ["POST"])
    def put(self, p, **kw): return self.route(p, ["PUT"])
    def patch(self, p, **kw): return self.route(p, ["PATCH"])
    def delete(self, p, **kw): return self.route(p, ["DELETE"])

    def static(self, prefix, directory):
        self.statics.append((prefix, directory))

    def error(self, status):
        def deco(func):
            self.errors[status] = func
            return func
        return deco

    def dispatch(self, req):
        # 静态文件
        for prefix, directory in self.statics:
            if req.path.startswith(prefix):
                rel = req.path[len(prefix):].lstrip("/")
                path = os.path.join(directory, rel)
                if os.path.isfile(path):
                    return Response.file(path)
        # 路由匹配
        for path, methods, func in self.routes:
            if req.method not in methods:
                continue
            pattern = re.sub(r"<(\w+)>", r"(?P<\1>[^/]+)", path)
            m = re.match("^" + pattern + "$", req.path)
            if m:
                try:
                    result = func(req, **m.groupdict())
                    return self._normalize(result)
                except HTTPError as e:
                    return self._error(e.status, e.message)
                except Exception as e:
                    if self.log:
                        self.log.error("路由错误 %s: %s", req.path, e)
                    return self._error(500, str(e))
        return self._error(404, "not found")

    def _error(self, status, msg):
        if status in self.errors:
            return self._normalize(self.errors[status](None))
        return Response({"ok": False, "error": msg}, status)

    def _normalize(self, result):
        if isinstance(result, Response):
            return result
        if isinstance(result, tuple):
            data, status = result
            return Response(data, status)
        return Response(result)

    def serve(self, host, port, threads=16):
        app = self
        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt, *a):
                if app.log:
                    app.log.info("HTTP " + fmt, *a)

            def _handle(self, method):
                from urllib.parse import urlparse, parse_qs
                p = urlparse(self.path)
                params = {k: v[0] for k, v in parse_qs(p.query).items()}
                length = int(self.headers.get("Content-Length", 0) or 0)
                body = self.rfile.read(length) if length else b""
                req = Request(method, p.path, params, dict(self.headers), body, self.client_address[0])
                try:
                    resp = app.dispatch(req)
                except Exception as e:
                    resp = Response({"ok": False, "error": str(e)}, 500)
                data = resp.body
                # 简单 gzip
                accept = self.headers.get("Accept-Encoding", "")
                ct = resp.headers.get("Content-Type", "")
                if "gzip" in accept and len(data) > 1024 and "text" not in ct and "json" not in ct:
                    data = gzip.compress(data)
                    resp.headers["Content-Encoding"] = "gzip"
                self.send_response(resp.status)
                for k, v in resp.headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                if method != "HEAD":
                    self.wfile.write(data)

            def do_GET(self): self._handle("GET")
            def do_POST(self): self._handle("POST")
            def do_PUT(self): self._handle("PUT")
            def do_PATCH(self): self._handle("PATCH")
            def do_DELETE(self): self._handle("DELETE")
            def do_HEAD(self): self._handle("HEAD")

        srv = ThreadingHTTPServer((host, port), Handler)
        srv.daemon_threads = True
        return srv
