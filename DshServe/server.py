#!/usr/bin/env python3
"""DshOS Server · 主程序：把配置、日志、数据库、监控、认证、服务、调度、HTTP 全部串起来。"""
import os
import sys
import time
import signal
import json
import argparse

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from core import config, log, Database, Monitor, Auth, ServiceManager, Scheduler, HAS_PSUTIL
from core.http import HTTPApp
from api import register_routes


def build_context():
    config.path = os.path.join(BASE, "config.json")
    config.load()
    log.level = __import__("core.logger", fromlist=["LEVELS"]).LEVELS.get(
        str(config.get("log.level", "INFO")).upper(), 20)
    log.file = os.path.join(BASE, config.get("log.file", "data/server.log"))
    os.makedirs(os.path.dirname(log.file) or ".", exist_ok=True)

    db_path = os.path.join(BASE, config.get("paths.data", "data"), "dshos.db")
    db = Database(db_path)
    monitor = Monitor(db, interval=2)
    auth = Auth(db, config, log)
    services = ServiceManager(log, db)
    scheduler = Scheduler(log, db)
    return {"config": config, "log": log, "db": db, "monitor": monitor,
            "auth": auth, "services": services, "scheduler": scheduler}


def register_builtins(ctx):
    """注册内置服务与定时任务——让系统真正'跑起来'。"""
    db, log, monitor = ctx["db"], ctx["log"], ctx["monitor"]
    services, scheduler = ctx["services"], ctx["scheduler"]

    # 服务 1：指标采集（每 2 秒）
    services.register("metrics-collector", monitor.sample, interval=2,
                      description="系统指标采集（CPU/内存/磁盘/网络）", autostart=True)

    # 服务 2：会话清理（每 60 秒）
    services.register("session-cleaner", ctx["auth"].cleanup, interval=60,
                      description="过期会话清理", autostart=True)

    # 服务 3：数据库事件落盘（每秒刷新事件，用 KV 记录心跳）
    def heartbeat():
        db.kv_set("heartbeat", time.time())
        db.kv_set("server_pid", os.getpid())
    services.register("heartbeat", heartbeat, interval=5,
                      description="系统心跳写入 KV", autostart=True)

    # 定时任务：每分钟记录一条运行日志
    def minutely():
        cur = monitor.current()
        log.info("定时快照 CPU=%s%% MEM=%s%%", cur.get("cpu"), cur.get("mem"))
        db.event("cron", "每分钟快照")
    scheduler.add("minutely-snapshot", "* * * * *", minutely, "每分钟记录系统快照")

    # 定时任务：每 5 分钟压缩数据库
    def vacuum():
        db.vacuum()
        log.info("数据库已压缩")
    scheduler.add("db-vacuum", "*/5 * * * *", vacuum, "每5分钟压缩 SQLite")


def main():
    parser = argparse.ArgumentParser(description="DshOS Server")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--no-monitor", action="store_true")
    args = parser.parse_args()

    ctx = build_context()
    if args.host:
        config.set("server.host", args.host)
    if args.port:
        config.set("server.port", args.port)
    if args.debug:
        config.set("server.debug", True)
        log.set_level("DEBUG")

    host = config.get("server.host", "0.0.0.0")
    port = int(config.get("server.port", 8326))
    threads = int(config.get("server.threads", 8))

    log.info("🐋 DshOS Server 启动中…")
    log.info("系统: %s", platform_info())
    register_builtins(ctx)
    if not args.no_monitor:
        ctx["monitor"].start()
    ctx["scheduler"].start()

    app = HTTPApp(name=config.get("server.name", "DshOS Server"), log=log,
                  gzip_enabled=config.get("server.gzip", True),
                  cors=config.get("server.cors", True))
    web_dir = os.path.join(BASE, config.get("paths.web", "web"))
    app.static("/static", web_dir)
    register_routes(app, ctx)

    def shutdown():
        log.info("正在关闭…")
        ctx["scheduler"].stop()
        ctx["monitor"].stop()
        ctx["services"].stop_all()
        ctx["db"].event("system", "服务器关闭")
        os._exit(0)

    ctx["shutdown"] = shutdown
    server = app.serve(host, port, threads)
    signal.signal(signal.SIGINT, lambda *_: shutdown())
    signal.signal(signal.SIGTERM, lambda *_: shutdown())

    log.info("✅ 监听 http://%s:%d  面板: /panel  API: /api", host, port)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        shutdown()


def platform_info():
    import platform
    return f"{platform.system()} {platform.machine()} Python {platform.python_version()} psutil={HAS_PSUTIL}"


if __name__ == "__main__":
    main()
