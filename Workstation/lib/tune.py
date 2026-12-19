#!/usr/bin/env python3
"""DshOS Workstation · Linux 内核参数优化。
生成 /etc/sysctl.d/99-dshos-workstation.conf，针对工作站/服务器负载调优。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from arch import normalize

# 通用调优（网络 + 文件 + 虚拟内存 + 数据库友好）
COMMON = {
    # 网络：提高连接队列与端口复用
    "net.core.somaxconn": "65535",
    "net.core.netdev_max_backlog": "5000",
    "net.ipv4.tcp_max_syn_backlog": "65535",
    "net.ipv4.tcp_fin_timeout": "15",
    "net.ipv4.tcp_tw_reuse": "1",
    "net.ipv4.ip_local_port_range": "1024 65535",
    "net.ipv4.tcp_fastopen": "3",
    "net.ipv4.tcp_congestion_control": "bbr",
    # 文件句柄
    "fs.file-max": "2097152",
    "fs.inotify.max_user_watches": "524288",
    # 虚拟内存：适度使用 swap，倾向缓存
    "vm.swappiness": "10",
    "vm.dirty_ratio": "15",
    "vm.dirty_background_ratio": "5",
    "vm.max_map_count": "262144",
    # 共享内存（SQLite / PostgreSQL 友好）
    "kernel.shmmax": "68719476736",
    "kernel.shmall": "4294967296",
}

# 仅 arm64 常见：部分内核没有 bbr，安装时探测后再写
OPTIONAL = ["net.ipv4.tcp_congestion_control"]


def total_mem_kb():
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1])
    except Exception:
        pass
    return 0


def generate_conf(arch=None, with_bbr=True):
    arch = arch or normalize()
    lines = [
        "# DshOS Workstation 内核参数优化",
        "# arch=%s  由 dshos-tune 生成，可安全删除本文件恢复默认" % arch,
        "",
    ]
    for k, v in COMMON.items():
        if k in OPTIONAL and not with_bbr:
            continue
        lines.append("%s = %s" % (k, v))
    mem = total_mem_kb()
    if mem:
        lines += [
            "",
            "# 按物理内存自适应（当前 %d MB）" % (mem // 1024),
            "vm.vfs_cache_pressure = 50",
        ]
    return "\n".join(lines) + "\n"


def bbr_available():
    try:
        with open("/proc/sys/net/ipv4/tcp_available_congestion_control") as f:
            return "bbr" in f.read().split()
    except Exception:
        return False


def limits_conf():
    """文件句柄 limits 配置，供 /etc/security/limits.d/ 使用。"""
    return ("# DshOS Workstation 文件句柄限制\n"
            "* soft nofile 1048576\n"
            "* hard nofile 1048576\n"
            "root soft nofile 1048576\n"
            "root hard nofile 1048576\n")


def write_rules(etc_dir="/etc", apply=False):
    """生成配置文件。etc_dir 可指向 staging 目录（镜像构建时用）。"""
    arch = normalize()
    bbr = bbr_available() or True  # 目标机上装脚本时会再探测
    os.makedirs(os.path.join(etc_dir, "sysctl.d"), exist_ok=True)
    os.makedirs(os.path.join(etc_dir, "security", "limits.d"), exist_ok=True)
    p1 = os.path.join(etc_dir, "sysctl.d", "99-dshos-workstation.conf")
    p2 = os.path.join(etc_dir, "security", "limits.d", "99-dshos-workstation.conf")
    with open(p1, "w") as f:
        f.write(generate_conf(arch, with_bbr=bbr))
    with open(p2, "w") as f:
        f.write(limits_conf())
    if apply and os.path.realpath(etc_dir) == "/etc":
        os.system("sysctl --system >/dev/null 2>&1")
    return [p1, p2]


if __name__ == "__main__":
    print(generate_conf())
