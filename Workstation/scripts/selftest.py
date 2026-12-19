#!/usr/bin/env python3
"""DshOS Workstation · 自检：架构 / 语法 / 模块 / 端到端 API。"""
import os
import sys
import json
import time
import subprocess
import threading

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "lib"))

PASS, FAIL = 0, 0

def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ✓ %s" % name)
    else:
        FAIL += 1
        print("  ✗ %s %s" % (name, detail))

def main():
    print("🐋 DshOS Workstation 自检\n")

    print("[1] 架构检测")
    from arch import detect, normalize, UnsupportedArchError
    a = detect()
    check("架构受支持", a["supported"], a.get("message", ""))
    check("64 位", a.get("pointer_bits") == 64)
    check("规范化名称", a.get("arch") in ("arm64", "x86_64"))
    # 32 位必须被拒绝
    for m in ["i686", "armv7l", "i386"]:
        try:
            normalize(m); check("拒绝 %s" % m, False)
        except UnsupportedArchError:
            check("拒绝 %s" % m, True)

    print("\n[2] 语法检查")
    for root, _, files in os.walk(BASE):
        for f in files:
            if f.endswith(".py"):
                p = os.path.join(root, f)
                r = subprocess.run([sys.executable, "-m", "py_compile", p], capture_output=True)
                check("编译 " + os.path.relpath(p, BASE), r.returncode == 0,
                      r.stderr.decode()[:120])

    print("\n[3] 模块导入")
    import http_server, ws_core, tune
    check("http_server", True)
    check("ws_core", True)
    check("tune", True)

    print("\n[4] 组件单元")
    import tempfile
    tmp = tempfile.mkdtemp()
    db = ws_core.Database(os.path.join(tmp, "t.db"))
    db.kv_set("k", {"a": 1}); check("DB KV", db.kv_get("k") == {"a": 1})
    db.event("test", "hello"); check("DB 事件", len(db.events()) == 1)
    fm = ws_core.FileManager(os.path.join(tmp, "ws"), db)
    fm.write("a/b.txt", "hi"); check("文件写入", fm.read("a/b.txt") == "hi")
    check("目录列表", len(fm.list_dir("a")["items"]) == 1)
    try:
        fm._safe("../../etc"); check("路径越界拦截", False)
    except ValueError:
        check("路径越界拦截", True)
    tc = ws_core.ToolChain(ws_core.Logger(os.path.join(tmp, "l.log")))
    check("工具探测", isinstance(tc.detect_all(), dict))

    print("\n[5] 端到端 API（临时端口）")
    port = 8499
    proc = subprocess.Popen([sys.executable, os.path.join(BASE, "bin", "dshos-ws.py"),
                             "--port", str(port)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        import urllib.request
        ok = False
        for _ in range(30):
            try:
                r = urllib.request.urlopen("http://127.0.0.1:%d/api/system/health" % port, timeout=1)
                data = json.load(r)
                ok = data.get("ok") and data["data"]["status"] == "ok"
                break
            except Exception:
                time.sleep(0.2)
        check("健康检查端点", ok)
        if ok:
            r = urllib.request.urlopen("http://127.0.0.1:%d/api/system/info" % port, timeout=2)
            d = json.load(r)["data"]
            check("架构信息", d["arch"]["arch"] in ("arm64", "x86_64"))
            r = urllib.request.urlopen("http://127.0.0.1:%d/api/tools/list" % port, timeout=2)
            check("工具链端点", isinstance(json.load(r)["data"], dict))
            r = urllib.request.urlopen("http://127.0.0.1:%d/panel" % port, timeout=2)
            check("面板页面", b"DshOS Workstation" in r.read())
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()

    print("\n%s  通过 %d · 失败 %d" % ("✅ SELFTEST PASS" if FAIL == 0 else "❌ SELFTEST FAIL", PASS, FAIL))
    sys.exit(1 if FAIL else 0)

if __name__ == "__main__":
    main()
