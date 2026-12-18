#!/bin/bash
# DshOS 流式命令执行器 —— 持续读串口直到静默，适配长输出命令
# 用法: bash dex.sh "命令" [静默秒数,默认3]
CMD="${1:-echo 'DshOS 7.14 在线'}"
QUIET="${2:-3}"
python3 - "$CMD" "$QUIET" <<'PY'
import socket,sys,time
cmd,quiet=sys.argv[1],float(sys.argv[2])
s=socket.create_connection(('127.0.0.1',4555),timeout=4)
s.settimeout(0.5)
time.sleep(0.4)
try: s.recv(65536)
except: pass
s.sendall(cmd.encode()+b'\n')
o=b''; last=time.time()
while True:
    try:
        d=s.recv(65536)
        if d:
            o+=d; last=time.time()
        elif time.time()-last>quiet:
            break
    except socket.timeout:
        if time.time()-last>quiet: break
    except Exception:
        break
s.close()
txt=o.decode('utf-8','ignore').replace('\x1b[?2004l','').replace('\x1b[?2004h','').replace('\r','')
# 去 ANSI 颜色码便于阅读
import re
txt=re.sub(r'\x1b\[[0-9;?]*[a-zA-Z]','',txt)
print(txt.strip())
PY
