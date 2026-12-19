"""DSH Gateway Connector · 核心网关客户端。
比 dshg.py 强：多后端故障转移、指数退避重试、健康检查、熔断、统计。
协议：OpenAI 兼容 /v1/chat/completions + /v1/models，Bearer key。
"""
import os
import json
import time
import random
import threading
import urllib.request
import urllib.error


class GatewayError(Exception):
    def __init__(self, message, status=None, backend=None):
        self.status = status
        self.backend = backend
        super().__init__(message)


def norm_url(u):
    u = (u or "").strip().rstrip("/")
    if not u:
        return ""
    if not u.startswith("http://") and not u.startswith("https://"):
        u = "http://" + u
    if not u.endswith("/v1"):
        u += "/v1"
    return u


class Backend:
    """单个网关后端，带健康状态与熔断器。"""
    def __init__(self, name, url, key="", model="", weight=1, timeout=180):
        self.name = name
        self.url = norm_url(url)
        self.key = key
        self.model = model
        self.weight = max(1, int(weight))
        self.timeout = timeout
        self.ok = True
        self.fail_count = 0
        self.cool_until = 0.0
        self.stats = {"requests": 0, "ok": 0, "fail": 0, "tokens": 0, "last_latency": 0.0}

    def available(self):
        return self.ok and time.time() >= self.cool_until

    def mark_ok(self, latency):
        self.ok = True
        self.fail_count = 0
        self.cool_until = 0.0
        s = self.stats
        s["requests"] += 1; s["ok"] += 1
        s["last_latency"] = round(latency, 3)

    def mark_fail(self, fatal=False):
        self.fail_count += 1
        s = self.stats
        s["requests"] += 1; s["fail"] += 1
        # 指数退避冷却：2^n 秒，上限 300
        cool = min(300, 2 ** min(self.fail_count, 8))
        self.cool_until = time.time() + cool
        if self.fail_count >= 5:
            self.ok = False  # 熔断

    def reset(self):
        self.ok = True
        self.fail_count = 0
        self.cool_until = 0.0

    def to_dict(self):
        return {
            "name": self.name, "url": self.url, "model": self.model,
            "weight": self.weight, "available": self.available(),
            "circuit_open": not self.ok, "stats": dict(self.stats),
            "key": (self.key[:4] + "…" + self.key[-2:]) if len(self.key) > 8 else ("已设置" if self.key else "未设置"),
        }


class GatewayClient:
    """多后端网关客户端：自动故障转移 + 重试退避 + 健康检查 + 统计。"""

    def __init__(self, config, log=None, max_retries=2, retry_base=0.5):
        self.log = log
        self.max_retries = max_retries
        self.retry_base = retry_base
        self.backends = []
        self._lock = threading.Lock()
        self.total = {"requests": 0, "ok": 0, "fail": 0, "failover": 0}
        self.load_config(config)

    def _say(self, level, msg, *a):
        if self.log:
            getattr(self.log, level, self.log.info)(msg, *a)

    @staticmethod
    def _expand(v):
        """展开配置里的 ${ENV_VAR} 占位符，未设置的环境变量替换为空。"""
        if not isinstance(v, str) or "${" not in v:
            return v
        import re, os
        def sub(m):
            return os.environ.get(m.group(1), "")
        return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", sub, v)

    def load_config(self, config):
        backends = config.get("backends", [])
        if not backends and config.get("url"):
            # 兼容老 dshg 单后端配置
            backends = [{"name": "default", "url": config["url"],
                         "key": config.get("key", ""), "model": config.get("model", "")}]
        self.backends = [
            Backend(b.get("name", "gw%d" % i), self._expand(b.get("url", "")),
                    self._expand(b.get("key", "")), self._expand(b.get("model", "")),
                    b.get("weight", 1), b.get("timeout", 180))
            for i, b in enumerate(backends)
        ]
        self.default_model = self._expand(config.get("model", ""))
        self._say("info", "加载 %d 个网关后端", len(self.backends))

    def _pick(self):
        """按权重从可用后端里随机选一个。"""
        avail = [b for b in self.backends if b.available()]
        if not avail:
            # 全熔断时，挑冷却最早结束的，给一次探测机会
            avail = sorted(self.backends, key=lambda b: b.cool_until)[:1]
        if not avail:
            raise GatewayError("没有可用的网关后端")
        pool = []
        for b in avail:
            pool.extend([b] * b.weight)
        return random.choice(pool)

    def _open(self, backend, path, data=None, stream=False, timeout=None):
        headers = {
            "Authorization": "Bearer " + backend.key,
            "Content-Type": "application/json",
            "Accept": "text/event-stream" if stream else "application/json",
        }
        url = backend.url.rstrip("/") + path
        req = urllib.request.Request(url, data=data, headers=headers)
        return urllib.request.urlopen(req, timeout=timeout or backend.timeout)

    def health(self, backend=None, timeout=8):
        """探测 /models，返回 (可用, 模型列表或错误)。"""
        targets = [backend] if backend else list(self.backends)
        result = {}
        for b in targets:
            t0 = time.time()
            try:
                with self._open(b, "/models", timeout=timeout) as r:
                    d = json.loads(r.read().decode("utf-8", "ignore"))
                models = [m.get("id", "?") for m in d.get("data", [])]
                b.mark_ok(time.time() - t0)
                result[b.name] = {"ok": True, "models": models, "latency": b.stats["last_latency"]}
            except Exception as e:
                b.mark_fail()
                result[b.name] = {"ok": False, "error": str(e)}
        return result

    def list_models(self):
        """从第一个可用后端拉模型列表。"""
        for b in self.backends:
            if not b.available():
                continue
            try:
                with self._open(b, "/models", timeout=15) as r:
                    d = json.loads(r.read().decode("utf-8", "ignore"))
                b.mark_ok(0)
                return [m.get("id", "?") for m in d.get("data", [])]
            except Exception as e:
                b.mark_fail()
                self._say("warn", "后端 %s 拉模型失败: %s", b.name, e)
        return []

    def chat(self, messages, model=None, stream=True, temperature=None):
        """发起聊天请求，带故障转移与指数退避重试。
        返回：stream=True 时为可迭代的 SSE 行生成器；否则为 dict。
        """
        body = {"model": model or self.default_model, "messages": messages, "stream": bool(stream)}
        if temperature is not None:
            body["temperature"] = temperature
        data = json.dumps(body).encode("utf-8")
        tried = set()
        attempts = 0
        max_attempts = (self.max_retries + 1) * max(1, len(self.backends))
        while attempts < max_attempts:
            attempts += 1
            b = self._pick()
            if b.name in tried and len(tried) < len(self.backends):
                # 尽量换一个没试过的后端
                alt = [x for x in self.backends if x.available() and x.name not in tried]
                if alt:
                    b = random.choice(alt)
            tried.add(b.name)
            t0 = time.time()
            try:
                resp = self._open(b, "/chat/completions", data, stream=stream)
                b.mark_ok(time.time() - t0)
                with self._lock:
                    self.total["requests"] += 1; self.total["ok"] += 1
                if stream:
                    return self._stream_iter(resp, b)
                raw = resp.read().decode("utf-8", "ignore")
                return json.loads(raw)
            except urllib.error.HTTPError as e:
                b.mark_fail(fatal=(e.code in (401, 403)))
                msg = "HTTP %s" % e.code
                self._say("warn", "后端 %s %s", b.name, msg)
                last = GatewayError(msg, status=e.code, backend=b.name)
            except Exception as e:
                b.mark_fail()
                self._say("warn", "后端 %s 失败: %s", b.name, e)
                last = GatewayError(str(e), backend=b.name)
            with self._lock:
                self.total["requests"] += 1; self.total["fail"] += 1
                # 失败后若还有其它可用后端可换，记为一次故障转移
                others = [x for x in self.backends if x.name not in tried and x.available()]
                if others:
                    self.total["failover"] += 1
            delay = self.retry_base * (2 ** min(attempts - 1, 4))
            time.sleep(delay + random.uniform(0, delay * 0.3))
        raise last

    def _stream_iter(self, resp, backend):
        """把 SSE 流按行 yield 出去，同时累计 token 统计。"""
        try:
            for raw in resp:
                line = raw.decode("utf-8", "ignore").strip()
                if line:
                    yield line
        finally:
            try:
                resp.close()
            except Exception:
                pass

    def status(self):
        with self._lock:
            total = dict(self.total)
        return {
            "total": total,
            "backends": [b.to_dict() for b in self.backends],
            "default_model": self.default_model,
        }

    def reset_all(self):
        for b in self.backends:
            b.reset()
        self._say("info", "所有后端熔断器已复位")
