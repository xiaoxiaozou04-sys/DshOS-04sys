#!/usr/bin/env python3
"""DshOS Server · dshctl 命令行管理工具（通过 HTTP API 操作运行中的服务器）。"""
import os
import sys
import json
import argparse
import urllib.request
import urllib.error
import urllib.parse

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

TOKEN_FILE = os.path.join(BASE, "data", "token")
URL_FILE = os.path.join(BASE, "data", "url")


def url():
    if os.path.exists(URL_FILE):
        return open(URL_FILE).read().strip()
    return "http://127.0.0.1:8326"


def token():
    return open(TOKEN_FILE).read().strip() if os.path.exists(TOKEN_FILE) else ""


def save_token(t):
    os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
    open(TOKEN_FILE, "w").write(t)
    os.chmod(TOKEN_FILE, 0o600)


def request(method, path, data=None, need_auth=True):
    headers = {"Content-Type": "application/json"}
    if need_auth and token():
        headers["Authorization"] = "Bearer " + token()
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url() + path, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read().decode()
            try:
                return json.loads(raw)
            except Exception:
                return raw
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        try:
            d = json.loads(body)
            print("错误:", d.get("error", body), file=sys.stderr)
        except Exception:
            print("错误:", e.code, body, file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as e:
        print("连接失败:", e.reason, "（服务器是否已启动？）", file=sys.stderr)
        sys.exit(1)


def out(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


def main():
    p = argparse.ArgumentParser(prog="dshctl", description="DshOS Server 管理工具")
    p.add_argument("--url", help="服务器地址")
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("status", help="系统状态")
    sub.add_parser("health", help="健康检查")
    sub.add_parser("metrics", help="当前指标")
    sub.add_parser("info", help="系统详细信息")

    lg = sub.add_parser("login", help="登录保存令牌")
    lg.add_argument("username", nargs="?", default="admin")
    lg.add_argument("password", nargs="?", default="admin123")

    sub.add_parser("logout", help="登出")
    sub.add_parser("me", help="当前身份")

    svc = sub.add_parser("service", help="服务管理")
    svc.add_argument("action", choices=["list", "start", "stop", "restart", "heal"])
    svc.add_argument("name", nargs="?")

    job = sub.add_parser("job", help="定时任务")
    job.add_argument("action", choices=["list", "enable", "disable", "remove", "run"])
    job.add_argument("name", nargs="?")

    kv = sub.add_parser("kv", help="KV 存储")
    kv.add_argument("action", choices=["list", "get", "set", "del"])
    kv.add_argument("key", nargs="?")
    kv.add_argument("value", nargs="?")

    usr = sub.add_parser("user", help="用户管理")
    usr.add_argument("action", choices=["list", "add", "del", "passwd"])
    usr.add_argument("username")
    usr.add_argument("value", nargs="?")

    lg2 = sub.add_parser("logs", help="查看日志")
    lg2.add_argument("-n", type=int, default=50)
    lg2.add_argument("--level")

    sub.add_parser("events", help="查看事件")
    sub.add_parser("config", help="查看配置")

    ex = sub.add_parser("exec", help="远程执行命令（需 root）")
    ex.add_argument("cmd")

    pg = sub.add_parser("ping", help="ping 主机")
    pg.add_argument("host", nargs="?", default="127.0.0.1")

    sub.add_parser("shutdown", help="关闭服务器（需 root）")

    a = p.parse_args()
    if a.url:
        os.makedirs(os.path.dirname(URL_FILE), exist_ok=True)
        open(URL_FILE, "w").write(a.url)
    if not a.cmd:
        p.print_help()
        return

    c = a.cmd
    if c == "status": out(request("GET", "/"))
    elif c == "health": out(request("GET", "/api/system/health", need_auth=False))
    elif c == "metrics": out(request("GET", "/api/metrics/current", need_auth=False))
    elif c == "info": out(request("GET", "/api/system/info"))
    elif c == "login":
        r = request("POST", "/api/auth/login", {"username": a.username, "password": a.password}, False)
        save_token(r["token"])
        print("✅ 已登录:", r["user"], "(", r["role"], ") 令牌已保存")
    elif c == "logout":
        request("POST", "/api/auth/logout", {})
        if os.path.exists(TOKEN_FILE): os.remove(TOKEN_FILE)
        print("已登出")
    elif c == "me": out(request("GET", "/api/auth/me"))
    elif c == "service":
        if a.action == "list": out(request("GET", "/api/services"))
        else:
            if not a.name: print("错误: 需要服务名", file=sys.stderr); sys.exit(1)
            out(request("POST", f"/api/services/{a.name}/{a.action}", {}))
    elif c == "job":
        if a.action == "list": out(request("GET", "/api/jobs"))
        elif a.action == "run": out(request("POST", "/api/jobs/run", {"name": a.name}))
        else:
            if not a.name: print("错误: 需要任务名", file=sys.stderr); sys.exit(1)
            out(request("POST", f"/api/jobs/{a.name}/{a.action}", {}))
    elif c == "kv":
        if a.action == "list": out(request("GET", "/api/kv"))
        elif a.action == "get": out(request("GET", "/api/kv/" + urllib.parse.quote(a.key)))
        elif a.action == "set":
            try: val = json.loads(a.value)
            except Exception: val = a.value
            out(request("PUT", "/api/kv/" + urllib.parse.quote(a.key), {"value": val}))
        elif a.action == "del": out(request("DELETE", "/api/kv/" + urllib.parse.quote(a.key)))
    elif c == "user":
        if a.action == "list": out(request("GET", "/api/users"))
        elif a.action == "add": out(request("POST", "/api/users", {"username": a.username, "password": a.value or "123456", "role": "user"}))
        elif a.action == "del": out(request("DELETE", "/api/users/" + urllib.parse.quote(a.username)))
        elif a.action == "passwd": out(request("POST", f"/api/users/{urllib.parse.quote(a.username)}/password", {"password": a.value}))
    elif c == "logs":
        q = f"/api/logs?n={a.n}" + (f"&level={a.level}" if a.level else "")
        out(request("GET", q))
    elif c == "events": out(request("GET", "/api/events"))
    elif c == "config": out(request("GET", "/api/system/config"))
    elif c == "exec": out(request("POST", "/api/tools/exec", {"cmd": a.cmd}))
    elif c == "ping": out(request("POST", "/api/tools/ping", {"host": a.host}))
    elif c == "shutdown": out(request("POST", "/api/system/shutdown", {}))


if __name__ == "__main__":
    main()
