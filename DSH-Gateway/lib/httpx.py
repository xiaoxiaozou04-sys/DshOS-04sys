"""DSH Gateway Connector · 轻量 HTTP 服务与日志。"""
import os
import re
import json
import time
import gzip
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler


class Logger:
    def __init__(self, path=None, level="INFO"):
        self.path = path
        self.level = level
        self._lock = threading.Lock()
        self.ring = []
        if path:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self._lv = {"DEBUG": 10, "INFO": 20, "WARN": 30, "ERROR": 40}

    def _w(self, level, msg, *a):
        if self._lv.get(level, 20) < self._lv.get(self.level, 20):
            return
        line = "[%s] %s %s" % (time.strftime("%H:%M:%S"), level, msg % a if a else msg)
        with self._lock:
            self.ring.append(line)
            if len(self.ring) > 500:
                self.ring.pop(0)
            if self.path:
                with open(self.path, "a") as f:
                    f.write(line + "\n")

    def debug(self, m, *a): self._w("DEBUG", m, *a)
    def info(self, m, *a): self._w("INFO", m, *a)
    def warn(self, m, *a): self._w("WARN", m, *a)
    def error(self, m, *a): self._w("ERROR", m, *a)


class HTTPError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message
        super().__init__(message)


class Request:
    def __init__(self, method, path, params, headers, body, ip):
        self.method, self.path, self.params = method, path, params
        self.headers, self._body, self.ip = headers, body, ip

    def get(self, k, d=None): return self.params.get(k, d)

    def json(self):
        try:
            return json.loads(self._body) if self._body else {}
        except Exception:
            return {}


class Response:
    def __init__(self, body, status=200, headers=None, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.body, self.status = body or b"", status
        self.headers = headers or {}
        self.headers.setdefault("Content-Type", ctype)


class HTTPApp:
    def __init__(self, log=None):
        self.routes, self.errors, self.log = [], {}, log

    def _route(self, path, methods):
        def deco(fn):
            self.routes.append((path, methods, fn))
            return fn
        return deco

    def get(self, p): return self._route(p, ["GET"])
    def post(self, p): return self._route(p, ["POST"])
    def delete(self, p): return self._route(p, ["DELETE"])

    def error(self, status):
        def deco(fn):
            self.errors[status] = fn
            return fn
        return deco

    def dispatch(self, req):
        for path, methods, fn in self.routes:
            if req.method not in methods:
                continue
            pat = re.sub(r"<(\w+)>", r"(?P<\1>[^/]+)", path)
            m = re.match("^" + pat + "$", req.path)
            if m:
                try:
                    return self._norm(fn(req, **m.groupdict()))
                except HTTPError as e:
                    return self._err(e.status, e.message)
                except Exception as e:
                    if self.log: self.log.error("路由 %s: %s", req.path, e)
                    return self._err(500, str(e))
        return self._err(404, "not found")

    def _err(self, status, msg):
        if status in self.errors:
            return self._norm(self.errors[status](None))
        return Response({"ok": False, "error": msg}, status)

    def _norm(self, r):
        if isinstance(r, Response): return r
        if isinstance(r, tuple): return Response(r[0], r[1])
        return Response(r)

    def serve(self, host, port, threads=16):
        app = self
        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            def log_message(self, fmt, *a): pass

            def _h(self, method):
                from urllib.parse import urlparse, parse_qs
                p = urlparse(self.path)
                params = {k: v[0] for k, v in parse_qs(p.query).items()}
                ln = int(self.headers.get("Content-Length", 0) or 0)
                body = self.rfile.read(ln) if ln else b""
                req = Request(method, p.path, params, dict(self.headers), body, self.client_address[0])
                try:
                    resp = app.dispatch(req)
                except Exception as e:
                    resp = Response({"ok": False, "error": str(e)}, 500)
                data = resp.body
                self.send_response(resp.status)
                for k, v in resp.headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                if method != "HEAD":
                    self.wfile.write(data)

            def do_GET(self): self._h("GET")
            def do_POST(self): self._h("POST")
            def do_DELETE(self): self._h("DELETE")
            def do_HEAD(self): self._h("HEAD")

        srv = ThreadingHTTPServer((host, port), H)
        srv.daemon_threads = True
        return srv
