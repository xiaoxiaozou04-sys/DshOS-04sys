#!/usr/bin/env python3
"""DshOS Workstation · 架构检测库。
只支持 64 位：aarch64/arm64 与 x86_64/amd64。明确拒绝任何 32 位架构。
"""
import os
import platform
import subprocess
import sys

# 支持的 64 位架构 -> 规范化名称
SUPPORTED = {
    "aarch64": "arm64",
    "arm64": "arm64",
    "x86_64": "x86_64",
    "amd64": "x86_64",
}

# 明确拒绝的 32 位 / 其它架构
REJECTED_32BIT = {
    "i386", "i486", "i586", "i686", "x86", "armv6l", "armv7l",
    "armv8l", "arm", "ppc", "mips", "mipsel",
}


class UnsupportedArchError(RuntimeError):
    pass


def raw_arch():
    """返回未经规范化的机器架构字符串。"""
    try:
        return platform.machine().strip().lower()
    except Exception:
        pass
    return os.uname().machine.strip().lower()


def normalize(machine=None):
    """把架构字符串规范化为 arm64 / x86_64；不支持则抛错。"""
    m = (machine or raw_arch()).lower()
    if m in SUPPORTED:
        return SUPPORTED[m]
    if m in REJECTED_32BIT:
        raise UnsupportedArchError(
            "不支持 32 位架构 '%s'。DshOS Workstation 仅支持 arm64 与 x86_64。" % m)
    raise UnsupportedArchError(
        "不支持的架构 '%s'。仅支持 arm64(aarch64) 与 x86_64(amd64) 64 位。" % m)


def is_64bit():
    """返回 (是否64位, 说明)。用 sys.maxsize 交叉验证，防止伪报。"""
    pointer_bits = 64 if sys.maxsize > 2 ** 32 else 32
    m = raw_arch()
    try:
        norm = normalize(m)
    except UnsupportedArchError as e:
        return False, str(e)
    if pointer_bits != 64:
        return False, "检测到 %s 位 Python 解释器，需要 64 位。" % pointer_bits
    return True, norm


def target_suffix():
    """返回包下载用的架构后缀，供 Nginx/工具链接使用。"""
    norm = normalize()
    return {"arm64": "arm64", "x86_64": "amd64"}[norm]


def detect():
    """完整检测，返回结构化结果。"""
    m = raw_arch()
    ok, info = is_64bit()
    return {
        "raw": m,
        "supported": ok,
        "arch": info if ok else None,
        "pointer_bits": 64 if sys.maxsize > 2 ** 32 else 32,
        "suffix": target_suffix() if ok else None,
        "message": info,
    }


def _apt_arch():
    """返回 Debian/Ubuntu 系的架构名，用于 apt 源。"""
    norm = normalize()
    return "arm64" if norm == "arm64" else "amd64"


if __name__ == "__main__":
    import json
    try:
        print(json.dumps(detect(), ensure_ascii=False, indent=2))
    except UnsupportedArchError as e:
        print(json.dumps({"supported": False, "error": str(e)}, ensure_ascii=False, indent=2))
        sys.exit(2)
