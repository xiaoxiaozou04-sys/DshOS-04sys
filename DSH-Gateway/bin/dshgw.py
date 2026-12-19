#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DSH Gateway Connector · CLI。
比 dshg.py 强：多后端管理、健康检查、故障转移状态、代理服务、统计面板。
"""
import os
import sys
import json
import time
import argparse

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "lib"))

from gateway import GatewayClient, GatewayError
from httpx import Logger
from proxy import GatewayProxy

BLU = "\033[38;5;39m"; CYN = "\033[38;5;45m"; GRN = "\033[1;32m"
YEL = "\033[1;33m"; RED = "\033[1;31m"; DIM = "\033[2m"; RST = "\033[0m"

DEFAULT_CONF = os.path.join(BASE, "config.json")


def load(cfg_path=DEFAULT_CONF):
    return GatewayProxy(cfg_path).config


def cmd_status(args):
    p = GatewayProxy(args.config)
    s = p.client.status()
    t = s["total"]
    print(BLU + "  DSH Gateway Connector · 状态" + RST)
    print("  " + "─" * 44)
    print("  请求 %s  成功 %s  失败 %s  故障转移 %s" % (t["requests"], t["ok"], t["fail"], t["failover"]))
    print("  默认模型: " + (s["default_model"] or "(未设置)"))
    print("  " + "─" * 44)
    for b in s["backends"]:
        mark = GRN + "●" if b["available"] else RED + "○"
        print("  %s %s  %s" % (mark + RST, b["name"], b["url"]))
        st = b["stats"]
        print("     权重=%s  请求=%s  成功=%s  失败=%s  延迟=%ss  密钥=%s"
              % (b["weight"], st["requests"], st["ok"], st["fail"], st["last_latency"], b["key"]))


def cmd_health(args):
    p = GatewayProxy(args.config)
    r = p.client.health()
    for name, v in r.items():
        if v["ok"]:
            print(GRN + "  ✓ %s  延迟 %.3fs  模型: %s" % (name, v["latency"], ", ".join(v["models"][:5])) + RST)
        else:
            print(RED + "  ✗ %s  %s" % (name, v["error"]) + RST)


def cmd_models(args):
    p = GatewayProxy(args.config)
    ms = p.client.list_models()
    if not ms:
        print(YEL + "  没有可用后端或拉模型失败" + RST)
        return
    print(BLU + "  网关模型：" + RST)
    for m in ms:
        print("    " + CYN + m + RST)


def cmd_chat(args):
    p = GatewayProxy(args.config)
    client = p.client
    msgs = []
    if args.message:
        msgs = [{"role": "user", "content": args.message}]
    else:
        print(BLU + "  DSH Gateway · 交互聊天（/exit 退出，/status 看状态）" + RST)
        while True:
            try:
                u = input(CYN + "你> " + RST).strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not u:
                continue
            if u in ("/exit", "/quit"):
                break
            if u == "/status":
                cmd_status(args); continue
            msgs.append({"role": "user", "content": u})
            _stream_chat(client, msgs, args.model)
            msgs.pop()

    if args.message:
        _stream_chat(client, msgs, args.model)


def _stream_chat(client, msgs, model):
    try:
        result = client.chat(msgs, model=model, stream=True)
        print(CYN + "🐋 " + RST, end="", flush=True)
        for line in result:
            if line.startswith("data: "):
                payload = line[6:].strip()
                if payload == "[DONE]":
                    break
                try:
                    d = json.loads(payload)
                    delta = d["choices"][0]["delta"].get("content", "")
                    if delta:
                        print(delta, end="", flush=True)
                except Exception:
                    pass
        print()
    except GatewayError as e:
        print(RED + "  ✗ 网关失败: %s (后端 %s)" % (e, e.backend) + RST)


def cmd_serve(args):
    os.makedirs(os.path.join(BASE, "data"), exist_ok=True)
    log = Logger(os.path.join(BASE, "data", "gateway.log"))
    p = GatewayProxy(args.config, log)
    srv = p.serve(args.host, args.port, args.threads)
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\n关闭中…")


def cmd_config(args):
    cfg = load(args.config)
    print(json.dumps(cfg, ensure_ascii=False, indent=2))


def cmd_selftest(args):
    import subprocess
    sys.exit(subprocess.call([sys.executable, os.path.join(BASE, "scripts", "selftest.py")]))


def main():
    ap = argparse.ArgumentParser(description="DSH Gateway Connector")
    ap.add_argument("--config", default=DEFAULT_CONF, help="配置文件路径")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("status", help="查看集群状态与统计"); s.set_defaults(fn=cmd_status)
    s = sub.add_parser("health", help="健康检查所有后端"); s.set_defaults(fn=cmd_health)
    s = cmd = sub.add_parser("models", help="列出网关模型"); cmd.set_defaults(fn=cmd_models)

    s = sub.add_parser("chat", help="聊天（无 -m 进入交互模式）")
    s.add_argument("-m", "--message", help="单条消息")
    s.add_argument("--model", help="指定模型")
    s.set_defaults(fn=cmd_chat)

    s = sub.add_parser("serve", help="启动 OpenAI 兼容代理 + 面板")
    s.add_argument("--host", default="0.0.0.0")
    s.add_argument("--port", type=int, default=8319)
    s.add_argument("--threads", type=int, default=16)
    s.set_defaults(fn=cmd_serve)

    s = sub.add_parser("config", help="打印当前配置（脱敏另见面板）"); s.set_defaults(fn=cmd_config)
    s = sub.add_parser("selftest", help="运行自检"); s.set_defaults(fn=cmd_selftest)

    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
