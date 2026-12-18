#!/bin/bash
# DshOS 7.14 — 基于 Linux 内核 (Debian 12 AArch64) 的 QEMU 虚拟机启动器
# 真正可启动的 Linux 系统，非裸机玩具内核

DIR=/sdcard/Download/DSH-Go/DshOS
IMG="$DIR/debian12-arm64.qcow2"
EFI=/usr/share/qemu-efi-aarch64/QEMU_EFI.fd
VARS="$DIR/efi-vars.fd"
DISK="$DIR/dshos-data.qcow2"
SEED="$DIR/seed.iso"

echo "🐋 DshOS 7.14 — Linux AArch64 Virtual Machine"
echo "─────────────────────────────────────────────"

[ -f "$IMG" ] || { echo "✗ 系统盘不存在: $IMG"; exit 1; }
[ -f "$EFI" ] || { echo "✗ UEFI 固件不存在: $EFI"; exit 1; }

# 数据盘（第一次自动建 8G）
[ -f "$DISK" ] || { echo "· 创建数据盘 8G..."; qemu-img create -f qcow2 "$DISK" 8G >/dev/null 2>&1; }

# EFI 变量区（可写，第一次从固件复制）
[ -f "$VARS" ] || cp "$EFI" "$VARS"

echo "· 内核    : Debian 12 Linux (AArch64)"
echo "· 内存    : 2048 MB"
echo "· CPU     : cortex-a57 × 4"
echo "· 串口    : stdio (当前终端)"
echo "· 关机    : guest 内 poweroff，或 Ctrl+A X"
echo "─────────────────────────────────────────────"

exec qemu-system-aarch64 \
  -M virt \
  -cpu cortex-a57 \
  -smp 4 \
  -m 2048 \
  -bios "$VARS" \
  -drive file="$IMG",if=none,id=hd0,format=qcow2 \
  -device virtio-blk-device,drive=hd0 \
  -drive file="$DISK",if=none,id=hd1,format=qcow2 \
  -device virtio-blk-device,drive=hd1 \
  -drive file="$SEED",if=none,id=cd0,media=cdrom,readonly=on \
  -device virtio-blk-device,drive=cd0 \
  -netdev user,id=net0,hostfwd=tcp::2222-:22,hostfwd=tcp::2323-:23 \
  -device virtio-net-device,netdev=net0 \
  -serial telnet:127.0.0.1:4555,server=on,wait=off \
  -display none
