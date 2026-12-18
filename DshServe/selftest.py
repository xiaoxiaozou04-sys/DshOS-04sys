#!/usr/bin/env python3
"""DshOS Server · 启动前自检：检查所有模块能否导入、目录是否齐全。"""
import os, sys
BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
mods = ["core.config", "core.logger", "core.db", "core.monitor",
        "core.auth", "core.services", "core.scheduler", "core.http", "api", "dshctl"]
ok = True
for m in mods:
    try:
        __import__(m)
        print("  ✓", m)
    except Exception as e:
        print("  ✗", m, repr(e)); ok = False
for d in ("data", "web", "data/logs"):
    os.makedirs(os.path.join(BASE, d), exist_ok=True)
print("SELFTEST", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
