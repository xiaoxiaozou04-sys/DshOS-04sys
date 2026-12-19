#!/usr/bin/env bash
# DshOS Workstation · 一键安装器
# 支持 arm64(aarch64) 与 x86_64(amd64)，拒绝 32 位。
# 目标：Ubuntu 24.04 / Debian 12+ / 其它 systemd 发行版。
set -euo pipefail

DSHOS_HOME="${DSHOS_HOME:-/opt/dshos-workstation}"
PKG_MGR=""
ARCH=""

say() { printf '\033[1;36m[DSHOS]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[DSHOS]\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m[DSHOS]\033[0m %s\n' "$*" >&2; exit 1; }

# ---------- 1. 架构识别（第一道门） ----------
detect_arch() {
  local m
  m="$(uname -m | tr '[:upper:]' '[:lower:]')"
  case "$m" in
    aarch64|arm64) ARCH="arm64" ;;
    x86_64|amd64)  ARCH="x86_64" ;;
    i386|i486|i586|i686|x86|armv6l|armv7l|armv8l|arm)
      die "不支持 32 位架构 '$m'。DshOS Workstation 仅支持 64 位（arm64 / x86_64）。" ;;
    *) die "不支持的架构 '$m'。仅支持 arm64(aarch64) 与 x86_64(amd64)。" ;;
  esac
  # 交叉验证：进程必须是 64 位
  if [ "$(getconf LONG_BIT 2>/dev/null || echo 64)" != "64" ]; then
    die "检测到 32 位运行环境，需要 64 位。"
  fi
  say "架构识别：$ARCH (64-bit) ✓"
}

# ---------- 2. 包管理器识别 ----------
detect_pkg() {
  if command -v apt-get >/dev/null 2>&1; then PKG_MGR="apt"
  elif command -v dnf >/dev/null 2>&1; then PKG_MGR="dnf"
  elif command -v yum >/dev/null 2>&1; then PKG_MGR="yum"
  elif command -v pacman >/dev/null 2>&1; then PKG_MGR="pacman"
  elif command -v apk >/dev/null 2>&1; then PKG_MGR="apk"
  else die "未识别到包管理器（apt/dnf/yum/pacman/apk）。" ; fi
  say "包管理器：$PKG_MGR"
}

install_apt() {
  apt-get update -y
  DEBIAN_FRONTEND=noninteractive apt-get install -y \
    nginx sqlite3 curl wget ca-certificates \
    build-essential git vim tmux htop jq unzip zip \
    python3 python3-pip python3-venv \
    net-tools procps lsof tree rsync openssh-server
}

install_dnf() {
  dnf install -y nginx sqlite curl wget ca-certificates \
    gcc make git vim tmux htop jq unzip zip \
    python3 python3-pip net-tools procps-ng lsof tree rsync openssh-server
}

install_yum() {
  yum install -y epel-release || true
  yum install -y nginx sqlite curl wget ca-certificates \
    gcc make git vim tmux htop jq unzip zip \
    python3 python3-pip net-tools procps lsof tree rsync openssh-server
}

install_pacman() {
  pacman -Syu --noconfirm
  pacman -S --noconfirm nginx sqlite curl wget ca-certificates \
    base-devel git vim tmux htop jq unzip zip \
    python3 python3-pip net-tools procps lsof tree rsync openssh
}

install_apk() {
  apk add --no-cache nginx sqlite curl wget ca-certificates \
    build-base git vim tmux htop jq unzip zip \
    python3 py3-pip net-tools procps lsof tree rsync openssh
}

install_packages() {
  say "安装系统工具链（Nginx / SQLite / 编译器 / 常用工具）…"
  case "$PKG_MGR" in
    apt) install_apt ;;
    dnf) install_dnf ;;
    yum) install_yum ;;
    pacman) install_pacman ;;
    apk) install_apk ;;
  esac
  say "工具链安装完成 ✓"
}

# ---------- 3. 内核参数优化 ----------
apply_tuning() {
  say "应用内核参数优化…"
  if command -v python3 >/dev/null 2>&1 && [ -f "$DSHOS_HOME/lib/tune.py" ]; then
    python3 -c "
import sys; sys.path.insert(0,'$DSHOS_HOME/lib')
import tune
files = tune.write_rules('/etc', apply=True)
print('  已写入:', ', '.join(files))
" || warn "内核参数生成失败（非 root 或受限于容器），跳过。"
  fi
}

# ---------- 4. 部署工作站程序 ----------
deploy() {
  say "部署 DshOS Workstation 到 $DSHOS_HOME …"
  mkdir -p "$DSHOS_HOME"/{bin,lib,etc,web,data,workspace,plugins}
  cp -r ./lib/. "$DSHOS_HOME/lib/" 2>/dev/null || true
  cp -r ./bin/. "$DSHOS_HOME/bin/" 2>/dev/null || true
  cp -r ./web/. "$DSHOS_HOME/web/" 2>/dev/null || true
  cp -r ./etc/. "$DSHOS_HOME/etc/" 2>/dev/null || true
  cp ./VERSION "$DSHOS_HOME/VERSION" 2>/dev/null || true
  chmod +x "$DSHOS_HOME/bin/"* 2>/dev/null || true
  say "部署完成 ✓"
}

# ---------- 5. 配置 Nginx 反向代理 ----------
setup_nginx() {
  say "配置 Nginx …"
  local conf_src="./etc/nginx-dshos.conf"
  if [ -f "$conf_src" ]; then
    case "$PKG_MGR" in
      apt|dnf|yum)
        cp "$conf_src" /etc/nginx/conf.d/dshos-workstation.conf 2>/dev/null || \
        cp "$conf_src" /etc/nginx/sites-available/dshos-workstation 2>/dev/null || true ;;
      *) cp "$conf_src" /etc/nginx/conf.d/dshos-workstation.conf 2>/dev/null || true ;;
    esac
    nginx -t 2>/dev/null && systemctl enable --now nginx >/dev/null 2>&1 || \
      warn "Nginx 配置未启用（可能无 systemd 或端口占用），可手动 systemctl enable nginx。"
  fi
}

# ---------- 6. 安装 systemd 服务 ----------
setup_systemd() {
  say "安装 systemd 服务…"
  if [ -d /etc/systemd/system ]; then
    cp ./systemd/*.service /etc/systemd/system/ 2>/dev/null || true
    systemctl daemon-reload 2>/dev/null || true
    systemctl enable --now dshos-workstation.service >/dev/null 2>&1 || \
      warn "systemd 服务未启动（非 systemd 环境），可用 bin/dshos-ws.py 手动运行。"
    say "systemd 服务已安装 ✓"
  else
    warn "未检测到 systemd，跳过服务安装。"
  fi
}

main() {
  say "🐋 DshOS Workstation 安装器"
  detect_arch
  detect_pkg
  install_packages
  deploy
  apply_tuning
  setup_nginx
  setup_systemd
  echo
  say "✅ 安装完成！"
  say "   手动启动: python3 $DSHOS_HOME/bin/dshos-ws.py --port 8400"
  say "   管理面板: http://<主机IP>:8400/panel"
  say "   架构: $ARCH"
}

main "$@"
