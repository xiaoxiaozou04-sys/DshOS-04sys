"""DshOS Workstation · 核心库：日志 / 数据库 / 插件 / 任务队列 / 文件 / 工具链。"""
import os
import re
import json
import time
import queue
import threading
import subprocess
import shutil
import sqlite3
import importlib.util
from collections import deque

# ---------------- 日志 ----------------
class Logger:
    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self._lock = threading.Lock()

    def _w(self, level, msg, *a):
        line = "[%s] %s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), level, msg % a if a else msg)
        with self._lock:
            with open(self.path, "a") as f:
                f.write(line)

    def info(self, m, *a): self._w("INFO", m, *a)
    def warn(self, m, *a): self._w("WARN", m, *a)
    def error(self, m, *a): self._w("ERROR", m, *a)

# ---------------- 数据库 ----------------
class Database:
    def __init__(self, path):
        self.path = path
        self._local = threading.local()
        with self._conn() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL, kind TEXT, message TEXT);
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, cmd TEXT, state TEXT,
                    output TEXT, created REAL, finished REAL);
            """)

    def _conn(self):
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, check_same_thread=False)
            c.row_factory = sqlite3.Row
            self._local.conn = c
        return c

    def execute(self, sql, params=()):
        with self._conn() as c:
            return c.execute(sql, params)

    def query(self, sql, params=()):
        with self._conn() as c:
            return [dict(r) for r in c.execute(sql, params).fetchall()]

    def one(self, sql, params=()):
        with self._conn() as c:
            r = c.execute(sql, params).fetchone()
            return dict(r) if r else None

    def kv_set(self, k, v):
        self.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, json.dumps(v, ensure_ascii=False)))

    def kv_get(self, k, default=None):
        r = self.one("SELECT v FROM kv WHERE k=?", (k,))
        return json.loads(r["v"]) if r else default

    def event(self, kind, message):
        self.execute("INSERT INTO events(ts,kind,message) VALUES (?,?,?)", (time.time(), kind, message))

    def events(self, limit=100):
        return self.query("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))

    def save_job(self, j):
        self.execute("INSERT OR REPLACE INTO jobs VALUES (?,?,?,?,?,?)",
                     (j["id"], j["cmd"], j["state"], j.get("output", ""),
                      j["created"], j.get("finished")))

    def get_job(self, jid):
        return self.one("SELECT * FROM jobs WHERE id=?", (jid,))

    def list_jobs(self, limit=50):
        return self.query("SELECT * FROM jobs ORDER BY created DESC LIMIT ?", (limit,))

# ---------------- 插件系统 ----------------
class PluginManager:
    def __init__(self, directory, log):
        self.dir = directory
        self.log = log
        self.plugins = {}
        os.makedirs(directory, exist_ok=True)
        cfg = os.path.join(directory, "plugins.json")
        self.cfg = cfg
        if not os.path.exists(cfg):
            json.dump({}, open(cfg, "w"))

    def _load_cfg(self):
        try:
            return json.load(open(self.cfg))
        except Exception:
            return {}

    def _save_cfg(self, cfg):
        json.dump(cfg, open(self.cfg, "w"), ensure_ascii=False, indent=2)

    def load_all(self):
        cfg = self._load_cfg()
        for name, meta in cfg.items():
            if meta.get("enabled"):
                self._try_load(name)

    def _try_load(self, name):
        path = os.path.join(self.dir, name + ".py")
        if not os.path.exists(path):
            return False
        try:
            spec = importlib.util.spec_from_file_location("dshos_plugin_" + name, path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            self.plugins[name] = mod
            self.log.info("插件已加载: %s", name)
            return True
        except Exception as e:
            self.log.error("插件加载失败 %s: %s", name, e)
            return False

    def list(self):
        cfg = self._load_cfg()
        out = []
        for name, meta in cfg.items():
            out.append({"name": name, "enabled": bool(meta.get("enabled")),
                        "loaded": name in self.plugins, "description": meta.get("description", "")})
        for f in os.listdir(self.dir):
            if f.endswith(".py"):
                name = f[:-3]
                if name not in cfg:
                    out.append({"name": name, "enabled": False, "loaded": False,
                                "description": "未注册插件"})
        return out

    def enable(self, name):
        cfg = self._load_cfg()
        cfg[name] = {"enabled": True, "description": cfg.get(name, {}).get("description", "")}
        self._save_cfg(cfg)
        self._try_load(name)

    def disable(self, name):
        cfg = self._load_cfg()
        cfg.setdefault(name, {})["enabled"] = False
        self._save_cfg(cfg)
        self.plugins.pop(name, None)

# ---------------- 异步任务队列 ----------------
class TaskQueue:
    def __init__(self, log, db):
        self.log = log
        self.db = db
        self.q = queue.Queue()
        self.running = True
        self.threads = []
        self.active = 0
        self.max_active = 4
        self._lock = threading.Lock()

    def start(self):
        for i in range(self.max_active):
            t = threading.Thread(target=self._worker, daemon=True, name="dshos-worker-%d" % i)
            t.start()
            self.threads.append(t)
        self.log.info("任务队列启动（%d worker）", self.max_active)

    def _worker(self):
        while self.running:
            try:
                jid = self.q.get(timeout=0.5)
            except queue.Empty:
                continue
            if jid is None:
                break
            j = self.db.get_job(jid)
            if not j:
                continue
            with self._lock:
                self.active += 1
            try:
                p = subprocess.run(j["cmd"], shell=True, capture_output=True,
                                   text=True, timeout=120, errors="replace")
                out = (p.stdout or "") + (p.stderr or "")
                state = "done" if p.returncode == 0 else "failed"
            except subprocess.TimeoutExpired:
                out = "TIMEOUT"; state = "timeout"
            except Exception as e:
                out = str(e); state = "failed"
            self.db.execute("UPDATE jobs SET state=?,output=?,finished=? WHERE id=?",
                            (state, out[-20000:], time.time(), jid))
            with self._lock:
                self.active -= 1
            self.q.task_done()

    def stop(self):
        self.running = False
        for _ in self.threads:
            self.q.put(None)

    def submit(self, cmd, timeout=120):
        jid = "j%d_%s" % (int(time.time() * 1000), os.urandom(3).hex())
        self.db.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?)",
                        (jid, cmd, "queued", "", time.time(), None))
        self.q.put(jid)
        self.log.info("任务提交 %s: %s", jid, cmd[:80])
        return jid

    def get(self, jid):
        r = self.db.get_job(jid)
        return r

    def list_jobs(self):
        return self.db.list_jobs()

# ---------------- 文件管理 ----------------
class FileManager:
    def __init__(self, root, db):
        self.root = os.path.abspath(root)
        self.db = db
        os.makedirs(self.root, exist_ok=True)

    def _safe(self, rel):
        p = os.path.abspath(os.path.join(self.root, rel or ""))
        if not (p == self.root or p.startswith(self.root + os.sep)):
            raise ValueError("路径越界")
        return p

    def list_dir(self, rel=""):
        p = self._safe(rel)
        items = []
        for name in sorted(os.listdir(p)):
            fp = os.path.join(p, name)
            st = os.stat(fp)
            items.append({"name": name, "type": "dir" if os.path.isdir(fp) else "file",
                          "size": st.st_size, "mtime": round(st.st_mtime, 1)})
        return {"path": rel, "items": items}

    def read(self, rel):
        p = self._safe(rel)
        if not os.path.isfile(p):
            raise ValueError("不是文件")
        return open(p, encoding="utf-8", errors="replace").read()

    def write(self, rel, content):
        p = self._safe(rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)

    def mkdir(self, rel):
        os.makedirs(self._safe(rel), exist_ok=True)

    def delete(self, rel):
        p = self._safe(rel)
        if p == self.root:
            raise ValueError("不能删除工作区根目录")
        if os.path.isdir(p):
            shutil.rmtree(p)
        else:
            os.remove(p)

    def search(self, q, limit=100):
        hits = []
        for dp, dns, fns in os.walk(self.root):
            for fn in fns:
                if q.lower() in fn.lower():
                    hits.append(os.path.relpath(os.path.join(dp, fn), self.root))
                    if len(hits) >= limit:
                        return hits
        return hits

# ---------------- 工具链 ----------------
class ToolChain:
    ALLOWED = {"nginx", "sqlite3", "curl", "git", "python3", "gcc", "make",
               "vim", "tmux", "htop", "jq", "tree", "rsync", "systemctl", "uname", "sysctl"}

    def __init__(self, log):
        self.log = log

    def _run(self, cmd, timeout=15):
        try:
            p = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                               timeout=timeout, errors="replace")
            return p.stdout.strip()
        except Exception:
            return ""

    def detect_all(self):
        out = {}
        for t in sorted(self.ALLOWED):
            path = self._run("command -v %s" % t)
            out[t] = {"installed": bool(path), "path": path or None}
        return out

    def uname(self):
        return self._run("uname -a")

    def cpu_percent(self):
        try:
            return float(self._run("awk '{print $1}' /proc/stat 2>/dev/null") or 0)
        except Exception:
            return 0.0

    def mem_percent(self):
        try:
            s = self._run("free -m | awk '/Mem:/{printf \"%.1f\", $3/$2*100}'")
            return float(s or 0)
        except Exception:
            return 0.0

    def disk_percent(self):
        try:
            s = self._run("df -h / | awk 'NR==2{gsub(\"%\",\"\",$5);print $5}'")
            return float(s or 0)
        except Exception:
            return 0.0

    def sysctl_snapshot(self):
        keys = ["net.core.somaxconn", "vm.swappiness", "fs.file-max",
                "net.ipv4.tcp_congestion_control", "vm.max_map_count"]
        out = {}
        for k in keys:
            out[k] = self._run("sysctl -n %s 2>/dev/null" % k)
        return out

    def run(self, name, args, timeout=30):
        if name not in self.ALLOWED:
            raise ValueError("工具不在白名单")
        safe_args = [str(a).replace(";", "").replace("&", "").replace("|", "") for a in args]
        cmd = " ".join([name] + safe_args)
        try:
            p = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                               timeout=timeout, errors="replace")
            return {"cmd": cmd, "code": p.returncode,
                    "stdout": p.stdout[-10000:], "stderr": p.stderr[-5000:]}
        except subprocess.TimeoutExpired:
            return {"cmd": cmd, "code": -1, "error": "timeout"}
