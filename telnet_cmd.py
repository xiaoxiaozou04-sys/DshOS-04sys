#!/usr/bin/env python3
# 在 DshOS 客人里通过 telnet 执行命令（自动登录 root/dshos）
import socket,sys,time,re
IAC=255;DO=253;WILL=251;WONT=252;DONT=254
HOST=sys.argv[1] if len(sys.argv)>1 else '127.0.0.1'
PORT=int(sys.argv[2]) if len(sys.argv)>2 else 2323
CMDS=sys.argv[3:]
s=socket.create_connection((HOST,PORT),timeout=6); s.settimeout(0.5)
def neg(d):
    o=bytearray();i=0
    while i<len(d):
        if d[i]==IAC and i+2<len(d):
            c,op=d[i+1],d[i+2]
            if c==DO: s.sendall(bytes([IAC,WONT,op]))
            elif c==WILL: s.sendall(bytes([IAC,DONT,op]))
            i+=3
        else: o.append(d[i]);i+=1
    return bytes(o)
def rd(t=1.0):
    o=b''; end=time.time()+t
    while time.time()<end:
        try:
            d=s.recv(65536)
            if not d: break
            o+=neg(d)
        except socket.timeout: pass
    return o.decode('utf-8','ignore')
out=rd(1.5)
if 'login:' in out:
    s.sendall(b'root\r\n'); time.sleep(0.4); rd(0.4)
    s.sendall(b'dshos\r\n'); time.sleep(0.8); out=rd(1.0)
# 等提示符
for _ in range(10):
    if re.search(r'[#$]\s*$', out): break
    out+=rd(0.5)
for c in CMDS:
    s.sendall(c.encode()+b'\r\n')
    time.sleep(0.6)
    o=rd(1.2)
    print(re.sub(r'\x1b\[[0-9;?]*[a-zA-Z]','',o).replace('\r',''))
s.sendall(b'exit\r\n'); time.sleep(0.3); s.close()
