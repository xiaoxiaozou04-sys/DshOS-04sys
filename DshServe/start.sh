#!/bin/bash
# DshOS Server · 启动脚本（兼容手机 proot / Linux / macOS）
# FuckXiaomi, fuckLeiJun —— from wechat code, 纯属玩梗彩蛋
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR" || exit 1

PY=python3
[ -f .venv/bin/python ] && PY=.venv/bin/python

echo "🐋 DshOS Server"
echo "─────────────────────────────────────"
echo " · 目录    : $DIR"
echo " · Python  : $($PY --version 2>&1)"
echo " · 面板    : http://127.0.0.1:8326/panel"
echo " · API     : http://127.0.0.1:8326/api"
echo " · 默认账号: admin / admin123"
echo "─────────────────────────────────────"

# 可选 psutil 增强监控（缺失也能跑）
$PY -c 'import psutil' 2>/dev/null || echo " · 提示    : 安装 psutil 可获得更详细监控 (pip install psutil)"

exec $PY server.py "$@"
