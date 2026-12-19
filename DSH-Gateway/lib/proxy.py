"""DSH Gateway Connector · 代理服务。
本机起一个 OpenAI 兼容端点，转发到后端网关集群，附带：
统计面板 / 健康检查 / 熔断复位 / 请求日志。比纯终端 dshg.py 强得多。
"""
import os
import json
import time
import threading
from gateway import GatewayClient, GatewayError
from httpx import HTTPApp, HTTPError, Response, Logger


class GatewayProxy:
    def __init__(self, config_path, log=None):
        self.config_path = config_path
        self.log = log or Logger()
        self.config = self._load()
        self.client = GatewayClient(self.config, self.log)
        self.logs = []

    def _load(self):
        try:
            with open(self.config_path) as f:
                return json.load(f)
        except Exception:
            return {"backends": [], "model": ""}

    def reload(self):
        self.config = self._load()
        self.client.load_config(self.config)
        self.log.info("配置已重载")

    def build_app(self):
        app = HTTPApp(self.log)
        client = self.client

        @app.get("/health")
        def health(req):
            return {"ok": True, "service": "dshgw", "ts": time.time()}

        @app.get("/status")
        def status(req):
            return {"ok": True, **client.status()}

        @app.get("/health/backends")
        def health_backends(req):
            return {"ok": True, "result": client.health()}

        @app.post("/reset")
        def reset(req):
            client.reset_all()
            return {"ok": True, "message": "熔断器已复位"}

        @app.post("/reload")
        def reload_cfg(req):
            self.reload()
            return {"ok": True}

        @app.get("/logs")
        def logs(req):
            n = int(req.get("n", 100))
            return {"ok": True, "logs": self.log.ring[-n:]}

        @app.get("/config")
        def cfg(req):
            # 脱敏 key
            c = json.loads(json.dumps(self.config))
            for b in c.get("backends", []):
                k = b.get("key", "")
                if len(k) > 8:
                    b["key"] = k[:4] + "…" + k[-2:]
            return {"ok": True, "config": c}

        # ---- OpenAI 兼容端点 ----
        @app.get("/v1/models")
        def models(req):
            try:
                ms = client.list_models()
                return {"object": "list", "data": [{"id": m, "object": "model"} for m in ms]}
            except Exception as e:
                raise HTTPError(502, str(e))

        @app.post("/v1/chat/completions")
        def chat(req):
            b = req.json()
            msgs = b.get("messages", [])
            if not msgs:
                raise HTTPError(400, "messages 不能为空")
            model = b.get("model") or None
            stream = bool(b.get("stream", False))
            self.log.info("chat 请求: %d 条消息, model=%s, stream=%s", len(msgs), model, stream)
            try:
                result = client.chat(msgs, model=model, stream=stream,
                                     temperature=b.get("temperature"))
            except GatewayError as e:
                raise HTTPError(502, "网关失败: %s (后端 %s)" % (e, e.backend))
            if stream:
                # SSE 透传
                lines = []
                for line in result:
                    lines.append(line)
                body = "\n".join(lines) + "\n\n"
                return Response(body, 200, ctype="text/event-stream; charset=utf-8")
            return Response(result, 200)

        @app.get("/panel")
        def panel(req):
            html = self._panel_html()
            return Response(html, 200, ctype="text/html; charset=utf-8")

        @app.get("/")
        def root(req): return panel(req)

        @app.error(404)
        def e404(req): return {"ok": False, "error": "not found"}, 404

        return app

    def _panel_html(self):
        return """<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>DSH Gateway</title>
<style>
:root{--bg:#0b1020;--p:#141b30;--l:#26325a;--t:#e6edff;--d:#8fa3cc;--a:#4ea3ff;--ok:#3ddc97;--bad:#ff5c7a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--t);font:13px/1.5 monospace;padding:18px}
h1{color:var(--a);font-size:18px}.card{background:var(--p);border:1px solid var(--l);border-radius:8px;padding:14px;margin:10px 0}
.m{display:inline-block;background:var(--p);border:1px solid var(--l);padding:8px 12px;border-radius:6px;margin:3px}
.m b{color:var(--ok)}.m.bad b{color:var(--bad)}table{width:100%;border-collapse:collapse;font-size:12px}
th,td{text-align:left;padding:6px;border-bottom:1px solid var(--l)}th{color:var(--a)}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--bad);margin-right:6px}
.dot.on{background:var(--ok)}pre{white-space:pre-wrap;font-size:11px;color:var(--d);max-height:300px;overflow:auto}
button{background:var(--a);color:#fff;border:0;border-radius:5px;padding:6px 12px;cursor:pointer;margin-right:6px}
</style></head><body>
<h1>🐋 DSH Gateway Connector</h1>
<div class="card"><h3>总览</h3><div id="total"></div>
<p><button onclick="act('/reset','POST')">复位熔断</button><button onclick="act('/reload','POST')">重载配置</button>
<button onclick="health()">健康检查</button></p></div>
<div class="card"><h3>后端集群</h3><table><thead><tr><th>状态</th><th>名称</th><th>地址</th><th>权重</th><th>请求</th><th>成功</th><th>失败</th><th>延迟</th></tr></thead><tbody id="be"></tbody></table></div>
<div class="card"><h3>请求日志</h3><pre id="logs"></pre></div>
<script>
async function j(p,o){return (await fetch(p,o)).json()}
async function refresh(){const d=await j('/status');const t=d.total;
document.getElementById('total').innerHTML=`<span class="m">请求 <b>${t.requests}</b></span><span class="m">成功 <b>${t.ok}</b></span><span class="m ${t.fail?'bad':''}">失败 <b>${t.fail}</b></span><span class="m">故障转移 <b>${t.failover}</b></span>`;
document.getElementById('be').innerHTML=d.backends.map(b=>`<tr><td><span class="dot ${b.available?'on':''}"></span>${b.circuit_open?'熔断':'正常'}</td><td>${b.name}</td><td>${b.url}</td><td>${b.weight}</td><td>${b.stats.requests}</td><td>${b.stats.ok}</td><td>${b.stats.fail}</td><td>${b.stats.last_latency}s</td></tr>`).join('');
const l=await j('/logs');document.getElementById('logs').textContent=(l.logs||[]).slice(-40).join('\\n')}
async function act(p,m){await fetch(p,{method:m});refresh()}
async function health(){const d=await j('/health/backends');alert(JSON.stringify(d.result,null,2));refresh()}
refresh();setInterval(refresh,3000);
</script></body></html>"""

    def serve(self, host, port, threads=16):
        app = self.build_app()
        srv = app.serve(host, port, threads)
        self.log.info("代理服务监听 http://%s:%d  面板 /panel", host, port)
        return srv
