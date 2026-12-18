#!/bin/bash
# DshOS 7.14 品牌化脚本 —— 在 Debian guest 内以 root 运行
# 把原版 Debian 12 改装成 DshOS 7.14 的样子

set -e
echo "🐋 正在把 Debian 12 改装为 DshOS 7.14 ..."

# 1. 主机名
hostnamectl set-hostname dshos 2>/dev/null || echo "dshos" > /etc/hostname
echo "127.0.1.1 dshos" >> /etc/hosts

# 2. 发行版身份
cat > /etc/dshos-release <<'EOF'
NAME="DshOS"
VERSION="7.14 (bookworm)"
ID=dshos
ID_LIKE=debian
PRETTY_NAME="DshOS 7.14 — a whale in a kernel"
VERSION_ID="7.14"
HOME_URL="https://dsh.local"
EOF
[ -f /etc/os-release ] && cp /etc/os-release /etc/os-release.debian.bak
cp /etc/dshos-release /etc/os-release

# 3. Logo + MOTD（登录时显示）
cat > /etc/update-motd.d/00-dshos-logo <<'EOF'
#!/bin/bash
printf '\033[38;5;39m'
cat <<'ART'
            ___
       .-'"     "-.
     /   .-"""-.   \      DshOS 7.14
    |  /  ◕   ◕  \  |     ─────────────────
    | |      ▽      | |    a whale in a kernel
     \ \    ___    / /
      '".-"`   `"-."'
         \__|__|__/
ART
printf '\033[0m'
echo ""
echo "  欢迎来到 \033[1;38;5;45mDshOS 7.14\033[0m · 基于 Linux 内核"
echo "  \033[2m输入 dshos 查看系统信息\033[0m"
echo ""
EOF
chmod +x /etc/update-motd.d/00-dshos-logo

# 4. dshos 系统信息命令（neofetch 风）
cat > /usr/local/bin/dshos <<'EOF'
#!/bin/bash
BLU='\033[38;5;39m'; CYN='\033[1;38;5;45m'; GRN='\033[1;32m'
DIM='\033[2m'; BLD='\033[1m'; RST='\033[0m'
printf "$BLU"
cat <<'ART'
            ___
       .-'"     "-.
     /   .-"""-.   \   DshOS 7.14
    |  /  ◕   ◕  \  |
    | |      ▽      | |
     \ \    ___    / /
      '".-"`   `"-."'
         \__|__|__/
ART
printf "$RST"
[ -f /etc/dshos-release ] && . /etc/dshos-release
kern=$(uname -r); arch=$(uname -m)
mem=$(free -h | awk 'NR==2{print $3"/"$2}')
up=$(uptime -p)
pkgs=$(dpkg -l 2>/dev/null | grep -c '^ii')
printf "$DIM  ─────────────────────────────────$RST\n"
printf "$BLU  OS      $RST DshOS 7.14 (Linux $kern)\n"
printf "$BLU  Host    $RST $(hostname)\n"
printf "$BLU  Kernel  $RST $kern\n"
printf "$BLU  Arch    $RST $arch\n"
printf "$BLU  Uptime  $RST $up\n"
printf "$BLU  Memory  $RST $mem\n"
printf "$BLU  Packages$RST $pkgs\n"
printf "$BLU  Shell   $RST $SHELL\n"
printf "$BLU  Theme   $RST Whale Blue\n"
printf "$DIM  ─────────────────────────────────$RST\n"
printf "$CYN$BLD  🐋  本鱼即系统，系统即本鱼$RST\n"
EOF
chmod +x /usr/local/bin/dshos

# 5. 彩色 bash 提示符
cat > /etc/profile.d/dshos-prompt.sh <<'EOF'
PS1='\n\[\033[38;5;39m\]╭─🐋 \[\033[1;38;5;45m\]DshOS 7.14\[\033[2m\]──\[\033[0m\] \[\033[1;32m\]\u\[\033[2m\]@\[\033[38;5;39m\]\h\[\033[2m\]:\[\033[38;5;45m\]\w\[\033[0m\]'
PS1+='\n\[\033[38;5;39m\]╰─\[\033[1;33m\]\$\[\033[0m\] '
EOF

echo "✓ DshOS 7.14 品牌化完成！"
echo "  退出重新登录即可看到新提示符。"
echo "  运行 'dshos' 查看系统信息。"
