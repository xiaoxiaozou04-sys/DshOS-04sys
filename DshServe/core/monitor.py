"""DshOS Server · 监控模块：CPU/内存/磁盘/网络采样，环形历史，供面板实时展示。"""
import os
import time
import socket
import platform
import threading
from collections import deque

try:
    import psutil
    HAS_PSUTIL = True
except Exception:
    HAS_PSUTIL = False


class Monitor:
    def __init__(self, db=None, history=120, interval=2):
        self.db = db
        self.interval = interval
        self.history = deque(maxlen=history)
        self._lock = threading.RLock()
        self._running = False
        self._thread = None
        self._net_last = None
        self._proc_cpu = None
        self.boot_time = time.time()

    # ---- 采样 ----
    def _sample_psutil(self):
        p = psutil
        # 在 proot / 受限容器里，部分 /proc 接口不可读；逐项降级容错
        def safe(fn, default):
            try:
                return fn()
            except Exception:
                return default
        cpu = safe(lambda: p.cpu_percent(interval=None), 0.0)
        mem = safe(lambda: p.virtual_memory(), None)
        if mem is None:
            return self._sample_basic()
        mem_pct = round(mem.percent, 1)
        mem_used, mem_total = mem.used, mem.total
        disk = safe(lambda: round(p.disk_usage("/").percent, 1), 0.0)
        net = safe(lambda: p.net_io_counters(), None)
        rx = getattr(net, "bytes_recv", 0) if net else 0
        tx = getattr(net, "bytes_sent", 0) if net else 0
        net_rx = net_tx = 0
        if net and self._net_last:
            dt = max(time.time() - self._net_last[0], 0.001)
            net_rx = int((rx - self._net_last[1]) / dt)
            net_tx = int((tx - self._net_last[2]) / dt)
        self._net_last = (time.time(), rx, tx)
        load = safe(lambda: [round(x, 2) for x in os.getloadavg()], [0, 0, 0])
        procs = safe(lambda: len(p.pids()), 0)
        return {
            "cpu": round(cpu, 1), "mem": mem_pct, "disk": round(disk, 1),
            "mem_used": mem_used, "mem_total": mem_total,
            "net_rx": net_rx, "net_tx": net_tx,
            "load": load, "processes": procs,
        }

    def _sample_basic(self):
        # 无 psutil 时用 /proc 采样
        cpu = 0.0
        try:
            with open("/proc/stat") as f:
                parts = f.readline().split()[1:]
            vals = list(map(int, parts))
            idle = vals[3] + vals[4]
            total = sum(vals)
            if self._proc_cpu:
                dt = total - self._proc_cpu[0]
                di = idle - self._proc_cpu[1]
                cpu = round(100 * (1 - di / dt), 1) if dt > 0 else 0.0
            self._proc_cpu = (total, idle)
        except Exception:
            pass
        mem_pct = 0.0
        mem_used = mem_total = 0
        try:
            info = {}
            with open("/proc/meminfo") as f:
                for line in f:
                    k, v = line.split(":")[0], line.split(":")[1].strip().split()
                    info[k] = int(v[0])
            mem_total = info.get("MemTotal", 0) * 1024
            mem_avail = info.get("MemAvailable", info.get("MemFree", 0)) * 1024
            mem_used = mem_total - mem_avail
            mem_pct = round(100 * mem_used / mem_total, 1) if mem_total else 0
        except Exception:
            pass
        disk = 0.0
        try:
            st = os.statvfs("/")
            disk = round(100 * (1 - st.f_bavail / st.f_blocks), 1)
        except Exception:
            pass
        return {
            "cpu": cpu, "mem": mem_pct, "disk": disk,
            "mem_used": mem_used, "mem_total": mem_total,
            "net_rx": 0, "net_tx": 0, "load": [0, 0, 0], "processes": 0,
        }

    def sample(self):
        d = self._sample_psutil() if HAS_PSUTIL else self._sample_basic()
        d["ts"] = time.time()
        with self._lock:
            self.history.append(d)
        if self.db:
            self.db.add_metric(d.get("cpu", 0), d.get("mem", 0), d.get("disk", 0),
                               d.get("net_rx", 0), d.get("net_tx", 0))
        return d

    def start(self):
        if self._running:
            return
        self._running = True
        self.sample()  # 立刻采一次，避免面板空白

        def loop():
            while self._running:
                time.sleep(self.interval)
                try:
                    self.sample()
                except Exception:
                    pass

        self._thread = threading.Thread(target=loop, daemon=True, name="monitor")
        self._thread.start()

    def stop(self):
        self._running = False

    def current(self):
        with self._lock:
            return dict(self.history[-1]) if self.history else self.sample()

    def series(self, n=60):
        with self._lock:
            return list(self.history)[-n:]

    def uptime(self):
        return int(time.time() - self.boot_time)

    def info(self):
        return {
            "hostname": socket.gethostname(),
            "platform": platform.platform(),
            "python": platform.python_version(),
            "arch": platform.machine(),
            "cpu_count": os.cpu_count() or 1,
            "has_psutil": HAS_PSUTIL,
            "boot_time": self.boot_time,
        }
