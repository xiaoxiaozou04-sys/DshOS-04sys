#!/usr/bin/env python3
"""DshOS Workstation · 工作站主控程序。
比 Server 版更强：真实 Linux 工具集成、文件管理、异步 Shell 任务、
内核/系统状态、插件系统、多工作区。仅支持 arm64 / x86_64。
"""
import os
import sys
import json
import time
import signal
import argparse
import threading
import subprocess
import queue

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # DSHOS_HOME
sys.path.insert(0, os.path.join(BASE, "lib"))

from arch import detect as arch_detect, UnsupportedArchError
import http_server as http
from ws_core import Database, Logger, PluginManager, TaskQueue, FileManager, ToolChain


APP_NAME = "DshOS Workstation"
VERSION_FILE = os.path.join(BASE, "VERSION")


def version():
    try:
        return open(VERSION_FILE).read().strip()
    except Exception:
        return "1.0.0"


def build_context():
    data_dir = os.path.join(BASE, "data")
    os.makedirs(data_dir, exist_ok=True)
    log = Logger(os.path.join(data_dir, "workstation.log"))
    db = Database(os.path.join(data_dir, "workstation.db"))
    ws_dir = os.path.join(BASE, "workspace")
    plugins = PluginManager(os.path.join(BASE, "plugins"), log)
    tasks = TaskQueue(log, db)
    files = FileManager(ws_dir, db)
    tools = ToolChain(log)
    return {
        "base": BASE, "log": log, "db": db, "files": files,
        "tasks": tasks, "tools": tools, "plugins": plugins,
        "arch": arch_detect(), "version": version(),
        "started": time.time(),
    }


def register_routes(app, ctx):
    log, db = ctx["log"], ctx["db"]
    files, tasks, tools, plugins = ctx["files"], ctx["tasks"], ctx["tools"], ctx["plugins"]

    def ok(data=None, **kw):
        d = {"ok": True}
        if data is not None:
            d["data"] = data
        d.update(kw)
        return d

    def err(msg, status=400):
        raise http.HTTPError(status, msg)

    # ---- 系统 ----
    @app.get("/api/system/info")
    def info(req):
        return ok({
            "name": APP_NAME, "version": ctx["version"],
            "arch": ctx["arch"], "uptime": round(time.time() - ctx["started"], 1),
            "python": sys.version.split()[0],
            "kernel": tools.uname(),
        })

    @app.get("/api/system/health")
    def health(req):
        return ok({"status": "ok", "cpu": tools.cpu_percent(),
                   "mem": tools.mem_percent(), "disk": tools.disk_percent()})

    @app.get("/api/kernel/params")
    def kernel_params(req):
        return ok(tools.sysctl_snapshot())

    # ---- 工具链（比 Server 强：真实集成系统工具） ----
    @app.get("/api/tools/list")
    def tool_list(req):
        return ok(tools.detect_all())

    @app.post("/api/tools/run")
    def tool_run(req):
        b = req.json()
        name = b.get("name", "")
        args = b.get("args", [])
        if name not in tools.ALLOWED:
            err("工具不在白名单: %s" % name, 403)
        r = tools.run(name, args, timeout=int(b.get("timeout", 30)))
        return ok(r)

    # ---- 文件管理（Server 版没有） ----
    @app.get("/api/files/list")
    def files_list(req):
        return ok(files.list_dir(req.get("path", "")))

    @app.get("/api/files/read")
    def files_read(req):
        return ok({"path": req.get("path", ""), "content": files.read(req.get("path", ""))})

    @app.post("/api/files/write")
    def files_write(req):
        b = req.json()
        files.write(b.get("path", ""), b.get("content", ""))
        db.event("file", "写入 %s" % b.get("path", ""))
        return ok()

    @app.post("/api/files/mkdir")
    def files_mkdir(req):
        files.mkdir(req.json().get("path", ""))
        return ok()

    @app.delete("/api/files/delete")
    def files_delete(req):
        files.delete(req.get("path", ""))
        db.event("file", "删除 %s" % req.get("path", ""))
        return ok()

    @app.get("/api/files/search")
    def files_search(req):
        return ok(files.search(req.get("q", "")))

    # ---- 异步 Shell 任务（Server 版是同步 exec） ----
    @app.post("/api/jobs/submit")
    def job_submit(req):
        b = req.json()
        cmd = b.get("cmd", "")
        if not cmd:
            err("cmd 不能为空")
        jid = tasks.submit(cmd, timeout=int(b.get("timeout", 120)))
        return ok({"id": jid})

    @app.get("/api/jobs")
    def job_list(req):
        return ok(tasks.list_jobs())

    @app.get("/api/jobs/<jid>")
    def job_get(req, jid):
        j = tasks.get(jid)
        if not j:
            err("任务不存在", 404)
        return ok(j)

    # ---- 插件系统（Server 版没有） ----
    @app.get("/api/plugins")
    def plugin_list(req):
        return ok(plugins.list())

    @app.post("/api/plugins/<name>/<action>")
    def plugin_action(req, name, action):
        if action == "enable":
            plugins.enable(name); return ok()
        if action == "disable":
            plugins.disable(name); return ok()
        err("未知操作", 404)

    # ---- SQLite 直查（工作站特色） ----
    @app.post("/api/sql/query")
    def sql_query(req):
        sql = req.json().get("sql", "")
        if not sql.lower().strip().startswith("select"):
            err("只允许 SELECT 查询", 403)
        try:
            return ok({"rows": db.query(sql)})
        except Exception as e:
            err("SQL 错误: %s" % e)

    # ---- 面板 ----
    @app.get("/panel")
    def panel(req):
        return http.Response.file(os.path.join(BASE, "web", "index.html"))

    @app.get("/")
    def root(req):
        return panel(req)

    @app.get("/api/events")
    def events(req):
        return ok(db.events(limit=int(req.get("limit", 100))))

    @app.error(404)
    def e404(req):
        return {"ok": False, "error": "not found"}, 404

    @app.error(500)
    def e500(req):
        return {"ok": False, "error": "internal error"}, 500


def main():
    ap = argparse.ArgumentParser(description=APP_NAME)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8400)
    args = ap.parse_args()

    # 架构门：启动即拒绝 32 位
    try:
        a = arch_detect()
    except UnsupportedArchError as e:
        print("❌ %s" % e, file=sys.stderr)
        sys.exit(2)
    if not a["supported"]:
        print("❌ 架构不受支持: %s" % a["message"], file=sys.stderr)
        sys.exit(2)

    ctx = build_context()
    ctx["log"].info("🐋 %s v%s 启动 · %s", APP_NAME, ctx["version"], a["arch"])

    tasks = ctx["tasks"]
    tasks.start()
    plugins = ctx["plugins"]
    plugins.load_all()

    app = http.HTTPApp(name=APP_NAME, log=ctx["log"])
    register_routes(app, ctx)

    def shutdown(*_):
        ctx["log"].info("关闭中…")
        tasks.stop()
        os._exit(0)

    ctx["shutdown"] = shutdown
    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    ctx["log"].info("✅ 监听 http://%s:%d  面板 /panel", args.host, args.port)
    srv = app.serve(args.host, args.port, threads=16)
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        shutdown()


if __name__ == "__main__":
    main()
