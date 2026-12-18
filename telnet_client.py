#!/usr/bin/env python3
# DshOS Telnet 客户端 —— 正确处理协商，可交互
# 用法: python3 telnet_client.py        （交互模式）
#       python3 telnet_client.py "命令"  （执行单条命令并退出）
import socket,sys,time,threading,select

HOST='127.0.0.1'; PORT=2323
IAC=255; DO=253; WILL=251; WONT=252; DONT=254

def neg(s,d):
    out=bytearray(); i=0
    while i<len(d):
        if d[i]==IAC and i+2<len(d):
            c,op=d[i+1],d[i+2]
            if c==DO: s.sendall(bytes([IAC,WONT,op]))
            elif c==WILL: s.sendall(bytes([IAC,DONT,op]))
            i+=3
        else: out.append(d[i]); i+=1
    return bytes(out)

def connect():
    s=socket.create_connection((HOST,PORT),timeout=6); s.settimeout(0.5)
    return s

def read_until(s,prompt=b'login:',timeout=8):
    o=b''; end=time.time()+timeout
    while time.time()<end:
        try:
            d=s.recv(65536)
            if d: o+=neg(s,d)
            if prompt in o: break
        except socket.timeout: pass
    return o

args=sys.argv[1:]
s=connect()
# 等 login
print(read_until(s,b'login:').decode('utf-8','ignore'),end='')
s.sendall(b'root\r\n'); read_until(s,b'Password:',3)
s.sendall(b'dshos\r\n'); time.sleep(0.8)
# 读掉欢迎信息
hello=b''
try:
    end=time.time()+5
    while time.time()<end:
        d=s.recv(65536)
        if d: hello+=neg(s,d)
        if hello.rstrip().endswith(b'#') or b'# ' in hello[-8:]: break
except: pass

if args:
    # 单条命令模式
    cmd=' '.join(args)
    s.sendall(cmd.encode()+b'\r\n'); time.sleep(2)
    out=b''
    try:
        end=time.time()+3
        while time.time()<end:
            d=s.recv(65536)
            if d: out+=neg(s,d)
    except: pass
    import re
    print(re.sub(r'\x1b\[[0-9;?]*[a-zA-Z]','',out.decode('utf-8','ignore')))
    s.close()
else:
    # 交互模式
    def sender():
        while True:
            c=sys.stdin.buffer.read(1)
            if not c: break
            s.sendall(c)
    threading.Thread(target=sender,daemon=True).start()
    while True:
        try:
            d=s.recv(65536)
            if not d: break
            sys.stdout.buffer.write(neg(s,d)); sys.stdout.buffer.flush()
        except socket.timeout: continue
        except: break
    s.close()
