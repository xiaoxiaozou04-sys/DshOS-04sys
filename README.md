# DshOS 7.14

由大肥鱼（BigFatFish）制作 · 基于 Debian 12（AArch64）的 QEMU 虚拟机系统，Powered by DSH。

> 真正的 Linux 内核（Debian 12 AArch64），不是裸机玩具内核。

## 功能特性

- 🐋 QEMU `virt` 机型 + UEFI 启动，AArch64 原生
- 💾 独立数据盘 `dshos-data.qcow2`，首次运行自动创建 8G
- 🌐 端口转发：SSH `2222 → 22`，Telnet `2323 → 23`
- 🖥️ 串口输出到 `telnet 127.0.0.1:4555`
- 🐟 `dshos.rc` 鲸鱼配色提示符与 Logo
- 🤖 `dshg.py`：DeepSeek Harness 网关终端客户端
- ☁️ cloud-init（`seed.iso` / `seed/`）自动初始化系统

## 文件说明

| 文件 | 说明 |
| --- | --- |
| `boot.sh` | QEMU 启动脚本（2048MB 内存，4× cortex-a57） |
| `debian12-arm64.qcow2` | Debian 12 ARM64 系统盘（Git LFS 管理，约 965MB） |
| `dshos-data.qcow2` | 数据盘 |
| `dshos.rc` | DshOS 终端主题（source 后生效） |
| `dshg.py` | DeepSeek Harness 网关终端客户端 |
| `install-guest.sh` | 客户机内安装配置脚本 |
| `connect.sh` | 连接客户机脚本 |
| `seed.iso` / `seed/` | cloud-init 配置 |
| `pytelnetd.py` / `telnet_client.py` / `telnet_cmd.py` | Telnet 串口工具 |
| `dex.sh` | 辅助脚本 |

## 快速开始

```bash
# 1. 克隆仓库
git clone https://github.com/xiaoxiaozou04-sys/DshOS-04sys.git
cd DshOS-04sys

# 2. 拉取 Git LFS 大文件（系统盘）
git lfs install
git lfs pull

# 3. 启动虚拟机
bash boot.sh
```

首次启动会在项目目录生成 `efi-vars.fd`（从 QEMU UEFI 固件复制）和 `dshos-data.qcow2`。

## 连接虚拟机

```bash
# SSH
ssh -p 2222 root@127.0.0.1

# Telnet
telnet 127.0.0.1 2323

# 串口控制台
telnet 127.0.0.1 4555
```

## 终端主题

在客户机内执行：

```bash
source /path/to/dshos.rc
```

## 依赖

- 宿主机：`qemu-system-aarch64`、`qemu-efi-aarch64`（UEFI 固件 `QEMU_EFI.fd`）
- Git + Git LFS（获取系统盘）

## 许可

[MIT License](LICENSE) — 可自由使用、修改、分发，只需保留版权声明。

---

Powered by [dsh](https://github.com/deepseek-harness)
