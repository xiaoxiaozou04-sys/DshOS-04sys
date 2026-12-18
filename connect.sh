#!/bin/bash
# 连接 DshOS 7.14 虚拟机串口（交互式）
# 用法: bash connect.sh   然后回车登录 root / 密码 dshos
HOST=127.0.0.1; PORT=4555
echo "🐋 连接 DshOS 7.14 串口 (Ctrl+C 退出连接，虚拟机继续跑)"
python3 - "$HOST" "$PORT" <<'PY'
import socket,sys,threading,time
h,p=sys.argv[1],int(sys.argv[2])
s=socket.create_connection((h,p),timeout=5)
time.sleep(0.4)
try: s.recv(8192); s.settimeout(0.5)
except: pass
s.sendall(b'\n')
def recv():
    while True:
        try:
            d=s.recv(8192)
            if not d: break
            sys.stdout.buffer.write(d); sys.stdout.buffer.flush()
        except Exception: break
threading.Thread(target=recv,daemon=True).start()
try:
    while True:
        c=sys.stdin.buffer.read(1)
        if not c: break
        s.sendall(c)
except KeyboardInterrupt: pass
finally: s.close()
PY
