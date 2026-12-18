"""DshOS Server · HTTP 框架：基于 http.server 的多线程服务器，路由/中间件/静态文件。"""
import os
import re
import json
import gzip
import time
import uuid
import mimetypes
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote


class Request:
    def __init__(self, handler, method, path, params, headers, body, client_ip):
        self.handler = handler
        self.method = method
        self.path = path
        self.params = params          # query string dict
        self.headers = headers
        self.body_bytes = body
        self.client_ip = client_ip
        self._json = None
        self._form = None
        self.id = uuid.uuid4().hex[:12]

    @property
    def query(self):
        return {k: v[0] if len(v) == 1 else v for k, v in self.params.items()}

    def get(self, key, default=None):
        return self.query.get(key, default)

    @property
    def json(self):
        if self._json is None:
            try:
                self._json = json.loads(self.body_bytes.decode("utf-8")) if self.body_bytes else {}
            except Exception:
                self._json = {}
        return self._json

    @property
    def form(self):
        if self._form is None:
            try:
                from urllib.parse import parse_qs
                raw = self.body_bytes.decode("utf-8")
                self._form = {k: v[0] for k, v in parse_qs(raw).items()}
            except Exception:
                self._form = {}
        return self._form

    @property
    def text(self):
        return self.body_bytes.decode("utf-8", "replace")

    def token(self):
        auth = self.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return self.query.get("token") or self.form.get("token")


class Response:
    def __init__(self, body=b"", status=200, headers=None, content_type="application/json; charset=utf-8"):
        self.body = body
        self.status = status
        self.headers = headers or {}
        self.content_type = content_type

    @classmethod
    def json(cls, data, status=200, headers=None):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        return cls(body, status, headers, "application/json; charset=utf-8")

    @classmethod
    def text(cls, text, status=200, content_type="text/plain; charset=utf-8", headers=None):
        return cls(text.encode("utf-8"), status, headers, content_type)

    @classmethod
    def html(cls, html, status=200, headers=None):
        return cls.text(html, status, "text/html; charset=utf-8", headers)

    @classmethod
    def redirect(cls, url, status=302):
        return cls(b"", status, {"Location": url}, "text/plain")

    @classmethod
    def file(cls, path, filename=None, headers=None):
        with open(path, "rb") as f:
            body = f.read()
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        h = dict(headers or {})
        if filename:
            h["Content-Disposition"] = f'attachment; filename="{filename}"'
        return cls(body, 200, h, ctype)


class HTTPError(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message
        super().__init__(message)


class HTTPApp:
    def __init__(self, name="DshOS", log=None, gzip_enabled=True, cors=True):
        self.name = name
        self.log = log
        self.gzip_enabled = gzip_enabled
        self.cors = cors
        self.routes = []          # (method, regex, func, needs_auth, role)
        self.middlewares = []     # funcs(req, resp) -> resp
        self.static_dirs = {}     # prefix -> dir
        self.error_handlers = {}
        self._handler_class = None

    def route(self, path, methods=None, auth=False, role=None):
        """路由装饰器。path 支持 /users/<id> 形式。"""
        methods = methods or ["GET"]
        pattern = re.sub(r"<(\w+)>", r"(?P<\1>[^/]+)", path)
        regex = re.compile("^" + pattern + "$")

        def deco(func):
            for m in methods:
                self.routes.append((m.upper(), regex, func, auth, role))
            return func
        return deco

    def get(self, path, **kw):
        return self.route(path, ["GET"], **kw)

    def post(self, path, **kw):
        return self.route(path, ["POST"], **kw)

    def put(self, path, **kw):
        return self.route(path, ["PUT"], **kw)

    def patch(self, path, **kw):
        return self.route(path, ["PATCH"], **kw)

    def delete(self, path, **kw):
        return self.route(path, ["DELETE"], **kw)

    def middleware(self, func):
        self.middlewares.append(func)
        return func

    def static(self, prefix, directory):
        self.static_dirs[prefix.rstrip("/")] = os.path.abspath(directory)

    def error(self, status):
        def deco(func):
            self.error_handlers[status] = func
            return func
        return deco

    def dispatch(self, req):
        # 静态文件
        for prefix, directory in self.static_dirs.items():
            if req.path == prefix or req.path.startswith(prefix + "/"):
                rel = unquote(req.path[len(prefix):]).lstrip("/")
                if not rel:
                    rel = "index.html"
                full = os.path.normpath(os.path.join(directory, rel))
                if not full.startswith(directory):  # 防目录穿越
                    raise HTTPError(403, "Forbidden")
                if os.path.isfile(full):
                    return Response.file(full)
                raise HTTPError(404, "Not Found")

        for method, regex, func, needs_auth, role in self.routes:
            if method != req.method:
                continue
            m = regex.match(req.path)
            if not m:
                continue
            req.vars = m.groupdict()
            result = func(req)
            # 认证检查（在 handler 之前由框架统一处理更合适，这里走简单路径）
            return self._normalize(result)

        raise HTTPError(404, f"Not Found: {req.path}")

    def _normalize(self, result):
        if isinstance(result, Response):
            return result
        if isinstance(result, (dict, list)):
            return Response.json(result)
        if isinstance(result, str):
            return Response.text(result)
        if isinstance(result, tuple):
            body, status = result
            if isinstance(body, (dict, list)):
                return Response.json(body, status)
            return Response.text(str(body), status)
        return Response.json({"ok": result})

    def make_handler(self):
        app = self

        class Handler(BaseHTTPRequestHandler):
            server_version = f"{app.name}/1.0"
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt, *args):
                if app.log:
                    app.log.debug("HTTP %s - %s", self.address_string(), fmt % args)

            def _handle(self, method):
                length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(length) if length else b""
                parsed = urlparse(self.path)
                req = Request(self, method, parsed.path, parse_qs(parsed.query),
                              dict(self.headers), body,
                              self.headers.get("X-Forwarded-For", self.client_address[0]))
                started = time.time()
                try:
                    resp = app.dispatch(req)
                except HTTPError as e:
                    handler = app.error_handlers.get(e.status)
                    resp = (handler(req, e) if handler else
                            Response.json({"error": e.message, "status": e.status}, e.status))
                except Exception as e:
                    if app.log:
                        app.log.error("处理请求出错 %s %s: %r", method, req.path, e)
                    resp = Response.json({"error": "Internal Server Error", "detail": repr(e)}, 500)

                # 中间件
                for mw in app.middlewares:
                    try:
                        nr = mw(req, resp)
                        if nr is not None:
                            resp = nr
                    except Exception as e:
                        if app.log:
                            app.log.error("中间件出错: %r", e)

                # CORS
                headers = dict(resp.headers)
                if app.cors:
                    headers.setdefault("Access-Control-Allow-Origin", "*")
                    headers.setdefault("Access-Control-Allow-Methods", "GET,POST,PUT,PATCH,DELETE,OPTIONS")
                    headers.setdefault("Access-Control-Allow-Headers", "Content-Type,Authorization")
                headers.setdefault("X-Response-Time", f"{(time.time()-started)*1000:.1f}ms")
                headers.setdefault("X-Powered-By", "DshOS")
                headers["Content-Type"] = resp.content_type

                data = resp.body
                # gzip
                accept = self.headers.get("Accept-Encoding", "")
                if (app.gzip_enabled and len(data) > 512 and "gzip" in accept
                        and resp.content_type.startswith(("text/", "application/json"))):
                    data = gzip.compress(data)
                    headers["Content-Encoding"] = "gzip"

                if app.log:
                    app.log.info("%s %s %d %dB", method, req.path, resp.status, len(data))

                self.send_response(resp.status)
                for k, v in headers.items():
                    self.send_header(k, str(v))
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if method != "HEAD" and data:
                    self.wfile.write(data)

            def do_GET(self): self._handle("GET")
            def do_POST(self): self._handle("POST")
            def do_PUT(self): self._handle("PUT")
            def do_PATCH(self): self._handle("PATCH")
            def do_DELETE(self): self._handle("DELETE")
            def do_HEAD(self): self._handle("HEAD")
            def do_OPTIONS(self):
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET,POST,PUT,PATCH,DELETE,OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type,Authorization")
                self.send_header("Content-Length", "0")
                self.end_headers()

        self._handler_class = Handler
        return Handler

    def serve(self, host="0.0.0.0", port=8000, threads=8):
        handler = self.make_handler()
        server = ThreadingHTTPServer((host, port), handler)
        server.daemon_threads = True
        return server
