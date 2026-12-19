#!/usr/bin/env python3
"""DSH Gateway Connector 自检：用本地 mock 验证故障转移/熔断/重试/代理/统计。"""
import os
import sys
import json
import time
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "lib"))

from gateway import GatewayClient, Backend, norm_url, GatewayError
from httpx import Logger, HTTPApp, Request, Response
from proxy import GatewayProxy

PASS = 0
FAIL = 0
def check(name, cond, detail=""):
    global PASS, FAIL
    if cond: PASS += 1; print("  ✓", name)
    else: FAIL += 1; print("  ✗", name, detail)

# ---------- mock OpenAI 后端 ----------
class Good(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path.endswith("/models"):
            body = json.dumps({"data": [{"id": "mock-good"}]}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_POST(self):
        ln = int(self.headers.get("Content-Length", 0)); self.rfile.read(ln)
        body = json.dumps({"id": "x", "choices": [{"message": {"role": "assistant", "content": "OK-GOOD"}}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

class Bad(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        self.send_response(503); self.send_header("Content-Length", "0"); self.end_headers()
    def do_POST(self):
        self.send_response(503); self.send_header("Content-Length", "0"); self.end_headers()

def serve(handler, port):
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

print("=== DSH Gateway Connector 自检 ===")
# 1. URL 规范化
check("norm_url 补协议", norm_url("example.com") == "http://example.com/v1")
check("norm_url 去重 /v1", norm_url("http://x/v1/") == "http://x/v1")

# 2. 后端状态与熔断
b = Backend("t", "http://127.0.0.1:1/v1")
check("后端初始可用", b.available())
for _ in range(6): b.mark_fail()
check("6 次失败后熔断", not b.ok and not b.available())
b.reset()
check("复位后恢复", b.available() and b.ok)

# 起 mock 服务
p_good = serve(Good, 18761)
p_bad = serve(Bad, 18762)
cfg = {"model": "mock-good", "backends": [
    {"name": "bad", "url": "http://127.0.0.1:18762/v1", "key": "", "weight": 1},
    {"name": "good", "url": "http://127.0.0.1:18761/v1", "key": "", "weight": 1},
]}
c = GatewayClient(cfg, Logger(), max_retries=2, retry_base=0.01)

# 3. 模型列表（跳过坏后端）
t0 = time.time()
ms = c.list_models()
check("拉模型从好后端拿到", ms == ["mock-good"], str(ms))

# 4. 聊天故障转移：坏后端高权重确保先被选中 → 失败后转移到好后端
cfg_fo = json.loads(json.dumps(cfg))
cfg_fo["backends"][0]["weight"] = 99  # bad 后端权重拉满，几乎必然先试它
c2 = GatewayClient(cfg_fo, Logger(), max_retries=2, retry_base=0.01)
r = c2.chat([{"role": "user", "content": "hi"}], stream=False)
check("故障转移后聊天成功", isinstance(r, dict) and r["choices"][0]["message"]["content"] == "OK-GOOD", str(r)[:120])
st = c2.status()
check("统计记录成功", st["total"]["ok"] >= 1, str(st["total"]))
check("统计记录故障转移", st["total"]["failover"] >= 1 and st["total"]["fail"] >= 1, str(st["total"]))

# 5. 健康检查
h = c.health()
check("健康检查识别坏后端", h["bad"]["ok"] is False, str(h.get("bad")))
check("健康检查识别好后端", h["good"]["ok"] is True, str(h.get("good")))

# 6. 代理服务（本地 HTTP）
cfg_path = os.path.join(BASE, "data", "selftest-config.json")
os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
json.dump(cfg, open(cfg_path, "w"))
px = GatewayProxy(cfg_path, Logger())
app = px.build_app()
def req(method, path, body=None):
    q = Request(method, path, {}, {}, json.dumps(body).encode() if body else b"", "127.0.0.1")
    return app.dispatch(q)
check("代理 /health", req("GET", "/health").status == 200)
check("代理 /status", json.loads(req("GET", "/status").body)["ok"])
check("代理 /health/backends", json.loads(req("GET", "/health/backends").body)["ok"])
check("代理 /panel HTML", b"DSH Gateway" in req("GET", "/panel").body)
resp = req("POST", "/v1/chat/completions", {"messages": [{"role": "user", "content": "x"}], "stream": False})
check("代理 chat 端点", resp.status == 200 and b"OK-GOOD" in resp.body, resp.body[:120].decode())

# 7. CLI 语法
import subprocess
for sub in ["status", "health", "models", "serve", "chat"]:
    r = subprocess.run([sys.executable, os.path.join(BASE, "bin", "dshgw.py"), sub, "--help"],
                       capture_output=True, timeout=10)
    check("CLI %s --help" % sub, r.returncode == 0, r.stderr.decode()[:80])

p_good.shutdown(); p_bad.shutdown()
print("\n%s 通过 %d · 失败 %d" % ("✅ SELFTEST PASS" if FAIL == 0 else "❌ SELFTEST FAIL", PASS, FAIL))
sys.exit(1 if FAIL else 0)
