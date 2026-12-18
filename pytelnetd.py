#!/usr/bin/env python3
# DshOS Telnet —— 极简实现，内建认证，直接起 bash
import socket, pty, os, select, urllib.request, urllib.parse

def handle(conn):
    try:
        conn.sendall(b'DshOS 7.14 login: ')
        user=b''
        while not user.endswith(b'\n'):
            d=conn.recv(1)
            if not d: return
            if d in (b'\r',b'\xff'): continue
            conn.sendall(d); user+=d
        conn.sendall(b'Password: ')
        pw=b''
        while not pw.endswith(b'\n'):
            d=conn.recv(1)
            if not d: return
            if d in (b'\r',b'\xff'): continue
            pw+=d
        conn.sendall(b'\r\n')
        if user.strip()!=b'root' or pw.strip()!=b'dshos':
            conn.sendall(b'Login incorrect\r\n'); return
        conn.sendall(b'Welcome to DshOS 7.14\r\n')
        pid,fd=pty.fork()
        if pid==0:
            os.environ['TERM']='xterm'
            os.execv('/bin/bash',['/bin/bash','-i'])
        def clean(d):
            o=bytearray(); i=0
            while i<len(d):
                if d[i]==0xff and i+2<len(d): i+=3
                else: o.append(d[i]); i+=1
            return bytes(o)
        while True:
            r,_,_=select.select([conn.fileno(),fd],[],[],5)
            if not r: continue
            for src in r:
                if src==conn.fileno():
                    d=conn.recv(4096)
                    if not d: return
                    os.write(fd,clean(d))
                else:
                    try: d=os.read(fd,4096)
                    except OSError: return
                    if not d: return
                    conn.sendall(d)
    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        try: conn.sendall(('ERR '+str(e)+'\r\n').encode())
        except: pass
        try:
            import urllib.request
            urllib.request.urlopen('http://10.0.2.2:8899/crash?e='+urllib.parse.quote(tb[-600:]), timeout=3)
        except: pass
    finally:
        try: conn.close()
        except: pass

def main():
    s=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    s.bind(('0.0.0.0',23)); s.listen(10)
    while True:
        c,_=s.accept()
        if os.fork()==0:
            s.close(); handle(c); os._exit(0)
        c.close()
if __name__=='__main__': main()
