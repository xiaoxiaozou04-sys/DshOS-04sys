#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DshOS · DeepSeek Harness 网关终端客户端 (dshg)"""
import sys, os, json, urllib.request, urllib.error

BLU = '\033[38;5;39m'
CYN = '\033[38;5;45m'
GRN = '\033[1;32m'
YEL = '\033[1;33m'
RED = '\033[1;31m'
DIM = '\033[2m'
BLD = '\033[1m'
RST = '\033[0m'

CONF_DIR = os.path.expanduser('~/.config/dshg')
CONF_PATH = os.path.join(CONF_DIR, 'config.json')
SYS_CONF = '/etc/dshg.json'


def load_config():
    cfg = {'url': '', 'key': '', 'model': ''}
    for p in (SYS_CONF, CONF_PATH):
        try:
            with open(p) as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    if os.environ.get('DSHG_URL'):
        cfg['url'] = os.environ['DSHG_URL']
    if os.environ.get('DSHG_KEY'):
        cfg['key'] = os.environ['DSHG_KEY']
    if os.environ.get('DSHG_MODEL'):
        cfg['model'] = os.environ['DSHG_MODEL']
    return cfg


def save_config(cfg):
    try:
        os.makedirs(CONF_DIR, exist_ok=True)
        with open(CONF_PATH, 'w') as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def norm_url(u):
    u = (u or '').strip().rstrip('/')
    if not u:
        return ''
    if not u.startswith('http://') and not u.startswith('https://'):
        u = 'http://' + u
    if not u.endswith('/v1'):
        u += '/v1'
    return u


def open_url(url, cfg, data=None, stream=False, timeout=180):
    headers = {
        'Authorization': 'Bearer ' + cfg.get('key', ''),
        'Content-Type': 'application/json',
        'Accept': 'text/event-stream' if stream else 'application/json',
    }
    req = urllib.request.Request(url, data=data, headers=headers)
    return urllib.request.urlopen(req, timeout=timeout)


def list_models(cfg):
    url = cfg['url'] + '/models'
    try:
        with open_url(url, cfg, timeout=20) as r:
            d = json.loads(r.read().decode('utf-8', 'ignore'))
        return [m.get('id', '?') for m in d.get('data', [])]
    except urllib.error.HTTPError as e:
        print(RED + '  ✗ 网关返回 HTTP %s' % e.code + RST)
    except Exception as e:
        print(RED + '  ✗ 网关不可达：%s' % e + RST)
    return []


def chat(cfg, messages):
    body = json.dumps({
        'model': cfg.get('model', ''),
        'messages': messages,
        'stream': True,
    }).encode()
    try:
        resp = open_url(cfg['url'] + '/chat/completions', cfg, body, stream=True)
    except urllib.error.HTTPError as e:
        try:
            txt = e.read().decode('utf-8', 'ignore')[:300]
        except Exception:
            txt = ''
        print(RED + '  ✗ 网关返回 HTTP %s %s' % (e.code, txt) + RST)
        return None
    except Exception as e:
        print(RED + '  ✗ 连不上网关：%s' % e + RST)
        return None

    ctype = resp.headers.get('Content-Type', '')
    out = []
    print(CYN + '🐋 ' + RST, end='', flush=True)
    if 'text/event-stream' in ctype:
        try:
            for raw in resp:
                line = raw.decode('utf-8', 'ignore').strip()
                if not line.startswith('data:'):
                    continue
                payload = line[5:].strip()
                if payload == '[DONE]':
                    break
                try:
                    j = json.loads(payload)
                except Exception:
                    continue
                for ch in j.get('choices', []) or []:
                    d = ch.get('delta') or {}
                    rc = d.get('reasoning_content')
                    ct = d.get('content')
                    if rc:
                        print(DIM + rc + RST, end='', flush=True)
                    if ct:
                        print(ct, end='', flush=True)
                        out.append(ct)
        finally:
            resp.close()
    else:
        try:
            j = json.loads(resp.read().decode('utf-8', 'ignore'))
            m = (j.get('choices') or [{}])[0].get('message') or {}
            ct = m.get('content') or ''
            print(ct, end='', flush=True)
            out.append(ct)
        finally:
            resp.close()
    print()
    return ''.join(out)


BANNER = (
    "\n"
    "            ___\n"
    "       .-'\"     \"-.\n"
    "     /   .-\"\"\"-.   \\     DshOS 7.14 · 网关终端\n"
    "    |  /  ◕   ◕  \\  |    DeepSeek Harness Gateway\n"
    "    | |      ▽      | |\n"
    "     \\ \\    ___    / /\n"
    "      '\".-\"`   `\"- .'\n"
    "         \\__|__|__/\n"
)


HELP = """命令：
  /models            列出网关模型
  /model <id>        切换模型
  /url <地址>        设置网关地址
  /key <密钥>        设置网关密钥
  /status            查看当前状态
  /clear             清空对话
  /help              显示帮助
  /exit              退出
"""


def status(cfg, nmsg):
    url = cfg.get('url') or '(未设置)'
    key = cfg.get('key') or ''
    km = (key[:4] + '…' + key[-2:]) if len(key) > 8 else ('已设置' if key else '未设置')
    print(BLU + '  ─────────────────────────────────────' + RST)
    print(BLU + '  网关  ' + RST + url)
    print(BLU + '  模型  ' + RST + (cfg.get('model') or '(未选择，用 /models 看)') )
    print(BLU + '  密钥  ' + RST + km + DIM + '   消息 %d 条' % nmsg + RST)
    print(BLU + '  ─────────────────────────────────────' + RST)


def repl(cfg):
    history = []
    print(BLU + BANNER + RST)
    print(GRN + '  ✓ 就绪' + RST + DIM + '  /help 看命令' + RST + '\n')
    status(cfg, 0)
    while True:
        try:
            line = input(BLU + '🐋 ' + RST)
        except (EOFError, KeyboardInterrupt):
            print()
            break
        line = line.strip()
        if not line:
            continue
        if line.startswith('/'):
            parts = line.split(None, 1)
            cmd = parts[0].lower()
            arg = parts[1].strip() if len(parts) > 1 else ''
            if cmd in ('/exit', '/quit'):
                break
            elif cmd == '/help':
                print(HELP)
            elif cmd == '/models':
                ms = list_models(cfg)
                if ms:
                    print(YEL + '  网关模型：' + RST)
                    for i, m in enumerate(ms, 1):
                        print('  %2d. %s' % (i, m))
            elif cmd == '/model':
                if arg:
                    cfg['model'] = arg
                    save_config(cfg)
                    print(GRN + '  ✓ 模型 → ' + arg + RST)
                else:
                    print(YEL + '  当前模型：' + (cfg.get('model') or '(未设置)') + RST)
            elif cmd == '/url':
                if arg:
                    cfg['url'] = norm_url(arg)
                    save_config(cfg)
                    print(GRN + '  ✓ 网关 → ' + cfg['url'] + RST)
                else:
                    print(YEL + '  当前网关：' + (cfg.get('url') or '(未设置)') + RST)
            elif cmd == '/key':
                if arg:
                    cfg['key'] = arg
                    save_config(cfg)
                    print(GRN + '  ✓ 密钥已更新' + RST)
            elif cmd == '/status':
                status(cfg, len(history))
            elif cmd == '/clear':
                history = []
                print(GRN + '  ✓ 对话已清空' + RST)
            else:
                print(YEL + '  未知命令，输入 /help' + RST)
            continue
        if not cfg.get('url'):
            print(RED + '  ✗ 还没设置网关，用 /url http://主机:端口/v1' + RST)
            continue
        history.append({'role': 'user', 'content': line})
        reply = chat(cfg, history)
        if reply is None:
            history.pop()
        else:
            history.append({'role': 'assistant', 'content': reply})
    print(DIM + 'bye · DshOS' + RST)


def main():
    cfg = load_config()
    args = sys.argv[1:]
    msg = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == '--url' and i + 1 < len(args):
            cfg['url'] = norm_url(args[i + 1]); i += 2; continue
        if a == '--key' and i + 1 < len(args):
            cfg['key'] = args[i + 1]; i += 2; continue
        if a == '--model' and i + 1 < len(args):
            cfg['model'] = args[i + 1]; i += 2; continue
        if a == '--models':
            for m in list_models(cfg):
                print(m)
            return
        msg.append(a)
        i += 1
    if msg:
        if not cfg.get('url'):
            print(RED + '✗ 未设置网关地址' + RST)
            return
        chat(cfg, [{'role': 'user', 'content': ' '.join(msg)}])
        return
    repl(cfg)


if __name__ == '__main__':
    main()
