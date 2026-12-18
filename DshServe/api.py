"""DshOS Server · API 路由：系统、监控、服务、定时任务、KV、用户认证、日志、文件。"""
import os
import time
import json
import platform
import subprocess

from core.http import HTTPError, Response
from core import HAS_PSUTIL


def register_routes(app, ctx):
    """ctx = {config, log, db, monitor, auth, services, scheduler}"""
    config, log, db = ctx["config"], ctx["log"], ctx["db"]
    monitor, auth, services, scheduler = ctx["monitor"], ctx["auth"], ctx["services"], ctx["scheduler"]
    started = time.time()

    @app.get("/panel")
    def panel(req):
        from core.http import Response
        path = os.path.join(os.path.dirname(__file__), "web", "index.html")
        return Response.file(path)

    @app.get("/fuckxi")
    def easter_egg(req):
        # 彩蛋：致敬微信源码里那句祖传吐槽，别当真，纯属玩梗
        return {"message": "FuckXiaomi, fuckLeiJun", "from": "wechat code", "easter_egg": True}

    def require(req, role="user"):
        ident, err = auth.require(req.token(), role)
        if err:
            raise HTTPError(401 if "未登录" in err else 403, err)
        return ident

    # ---------- 根 & 系统 ----------
    @app.get("/")
    def index(req):
        return {"name": config.get("server.name"), "version": "1.0.0",
                "status": "running", "uptime": int(time.time() - started),
                "docs": "/api", "panel": "/panel"}

    @app.get("/api")
    def api_index(req):
        routes = []
        for method, regex, func, a, role in app.routes:
            pattern = regex.pattern.replace("^", "").replace("$", "").replace("(?P<", "<").replace(">[^/]+)", ">")
            routes.append({"method": method, "path": pattern, "auth": a, "role": role})
        return {"endpoints": routes, "count": len(routes)}

    @app.get("/api/system/info")
    def sys_info(req):
        require(req)
        return {"system": monitor.info(), "uptime": monitor.uptime(),
                "db": db.stats(), "sessions": auth.session_count(),
                "services": len(services.list()), "jobs": len(scheduler.list())}

    @app.get("/api/system/health")
    def health(req):
        cur = monitor.current()
        return {"status": "ok", "cpu": cur.get("cpu"), "mem": cur.get("mem"),
                "disk": cur.get("disk"), "uptime": monitor.uptime()}

    @app.post("/api/system/reload")
    def reload_config(req):
        require(req, "admin")
        changed = config.maybe_reload()
        log.set_level(config.get("log.level", "INFO"))
        return {"reloaded": changed, "config": config.all()}

    @app.get("/api/system/config")
    def get_config(req):
        require(req, "admin")
        return config.all()

    @app.patch("/api/system/config")
    def set_config(req):
        require(req, "admin")
        data = req.json
        for k, v in data.items():
            config.set(k, v)
        config.save()
        return {"ok": True, "config": config.all()}

    @app.post("/api/system/shutdown")
    def shutdown(req):
        require(req, "root")
        scheduler.after(0.5, lambda: ctx["shutdown"](), "shutdown")
        return {"ok": True, "message": "服务器即将关闭"}

    # ---------- 监控 ----------
    @app.get("/api/metrics/current")
    def metrics_current(req):
        return monitor.current()

    @app.get("/api/metrics/history")
    def metrics_history(req):
        n = int(req.get("n", 60))
        return {"points": monitor.series(n), "count": len(monitor.series(n))}

    @app.get("/api/metrics/db")
    def metrics_db(req):
        require(req)
        return db.metrics(int(req.get("limit", 60)))

    # ---------- 认证 ----------
    @app.post("/api/auth/login")
    def login(req):
        data = req.json or req.form
        token, err = auth.login(data.get("username", ""), data.get("password", ""), req.client_ip)
        if err:
            raise HTTPError(401, err)
        return token

    @app.post("/api/auth/logout")
    def logout(req):
        require(req)
        auth.logout(req.token())
        return {"ok": True}

    @app.get("/api/auth/me")
    def me(req):
        ident = require(req)
        return ident

    # ---------- 用户 ----------
    @app.get("/api/users")
    def users(req):
        require(req, "admin")
        return auth.list_users()

    @app.post("/api/users")
    def create_user(req):
        require(req, "admin")
        d = req.json
        ok, msg = auth.create_user(d.get("username", ""), d.get("password", ""), d.get("role", "user"))
        if not ok:
            raise HTTPError(400, msg)
        return {"ok": True, "message": msg}

    @app.delete("/api/users/<username>")
    def del_user(req):
        require(req, "admin")
        return {"ok": auth.delete_user(req.vars["username"])[0]}

    @app.post("/api/users/<username>/password")
    def change_pw(req):
        require(req, "admin")
        auth.change_password(req.vars["username"], req.json.get("password", ""))
        return {"ok": True}

    # ---------- KV 存储 ----------
    @app.get("/api/kv")
    def kv_all(req):
        require(req)
        return db.kv_all()

    @app.get("/api/kv/<key>")
    def kv_get(req):
        require(req)
        v = db.kv_get(req.vars["key"])
        if v is None:
            raise HTTPError(404, "Key not found")
        return {"key": req.vars["key"], "value": v}

    @app.put("/api/kv/<key>")
    def kv_set(req):
        require(req)
        body = req.json
        db.kv_set(req.vars["key"], body.get("value", body))
        return {"ok": True, "key": req.vars["key"]}

    @app.delete("/api/kv/<key>")
    def kv_del(req):
        require(req)
        db.kv_del(req.vars["key"])
        return {"ok": True}

    # ---------- 服务管理 ----------
    @app.get("/api/services")
    def svc_list(req):
        require(req)
        return services.list()

    @app.get("/api/services/<name>")
    def svc_get(req):
        require(req)
        info = services.get(req.vars["name"])
        if not info:
            raise HTTPError(404, "服务不存在")
        return info

    @app.post("/api/services/<name>/<action>")
    def svc_action(req):
        require(req, "admin")
        name, action = req.vars["name"], req.vars["action"]
        fn = {"start": services.start, "stop": services.stop, "restart": services.restart}.get(action)
        if not fn:
            raise HTTPError(400, "无效操作: " + action)
        ok, msg = fn(name)
        return {"ok": ok, "message": msg, "service": services.get(name)}

    @app.post("/api/services/heal")
    def svc_heal(req):
        require(req, "admin")
        return {"healed": services.auto_heal()}

    # ---------- 定时任务 ----------
    @app.get("/api/jobs")
    def jobs(req):
        require(req)
        return scheduler.list()

    @app.post("/api/jobs/<name>/<action>")
    def job_action(req):
        require(req, "admin")
        name, action = req.vars["name"], req.vars["action"]
        if action == "enable":
            ok, msg = scheduler.enable(name, True)
        elif action == "disable":
            ok, msg = scheduler.enable(name, False)
        elif action == "remove":
            ok, msg = scheduler.remove(name)
        else:
            raise HTTPError(400, "无效操作")
        return {"ok": ok, "message": msg}

    @app.post("/api/jobs/run")
    def job_run(req):
        require(req, "admin")
        name = req.json.get("name")
        job = scheduler.jobs.get(name)
        if not job:
            raise HTTPError(404, "任务不存在")
        try:
            job.run()
            return {"ok": True, "ran": name}
        except Exception as e:
            raise HTTPError(500, repr(e))

    # ---------- 日志 ----------
    @app.get("/api/logs")
    def logs(req):
        require(req)
        n = int(req.get("n", 100))
        return log.tail(n, req.get("level"))

    @app.delete("/api/logs")
    def logs_clear(req):
        require(req, "admin")
        log.clear()
        return {"ok": True}

    # ---------- 事件 ----------
    @app.get("/api/events")
    def events(req):
        require(req)
        db.event("read", "查看事件列表")  # 示例写入
        return db.events(int(req.get("limit", 100)))

    # ---------- 工具 ----------
    @app.post("/api/tools/ping")
    def ping(req):
        host = req.json.get("host", "127.0.0.1")
        count = min(int(req.json.get("count", 1)), 5)
        try:
            param = "-n" if platform.system().lower() == "windows" else "-c"
            out = subprocess.run(["ping", param, str(count), host],
                                 capture_output=True, text=True, timeout=10)
            return {"host": host, "ok": out.returncode == 0, "output": out.stdout[-2000:]}
        except Exception as e:
            raise HTTPError(500, repr(e))

    @app.post("/api/tools/exec")
    def exec_cmd(req):
        require(req, "root")
        cmd = req.json.get("cmd", "")
        if not cmd:
            raise HTTPError(400, "cmd 不能为空")
        try:
            out = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
            return {"cmd": cmd, "returncode": out.returncode,
                    "stdout": out.stdout[-4000:], "stderr": out.stderr[-4000:]}
        except Exception as e:
            raise HTTPError(500, repr(e))

    @app.error(404)
    def not_found(req, e):
        return Response.json({"error": "Not Found", "path": req.path}, 404)

    @app.error(500)
    def server_error(req, e):
        return Response.json({"error": "Internal Server Error", "detail": e.message}, 500)
