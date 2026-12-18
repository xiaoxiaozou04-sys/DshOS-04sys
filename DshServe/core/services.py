"""DshOS Server · 服务模块：注册、启动、停止、重启后台服务，带健康状态与自动拉起。"""
import time
import threading


class Service:
    """一个后台服务：目标函数 + 间隔循环，或一次性守护线程。"""
    def __init__(self, name, target, interval=0, daemon=True, description=""):
        self.name = name
        self.target = target
        self.interval = interval
        self.daemon = daemon
        self.description = description
        self.status = "stopped"
        self.started_at = None
        self.runs = 0
        self.errors = 0
        self.last_error = None
        self._stop = threading.Event()
        self._thread = None
        self._lock = threading.RLock()

    def start(self):
        with self._lock:
            if self.status == "running":
                return False, "已在运行"
            self._stop.clear()
            self.status = "running"
            self.started_at = time.time()

            def loop():
                # 首次立即执行
                while not self._stop.is_set():
                    try:
                        self.target()
                        with self._lock:
                            self.runs += 1
                    except Exception as e:
                        with self._lock:
                            self.errors += 1
                            self.last_error = repr(e)
                    if self.interval <= 0:
                        break
                    self._stop.wait(self.interval)

            self._thread = threading.Thread(target=loop, daemon=self.daemon, name=f"svc-{self.name}")
            self._thread.start()
            return True, "已启动"

    def stop(self):
        with self._lock:
            if self.status != "running":
                return False, "未在运行"
            self._stop.set()
            self.status = "stopped"
            return True, "已停止"

    def restart(self):
        self.stop()
        return self.start()

    def info(self):
        with self._lock:
            return {
                "name": self.name, "description": self.description,
                "status": self.status, "interval": self.interval,
                "started_at": self.started_at, "runs": self.runs,
                "errors": self.errors, "last_error": self.last_error,
                "uptime": int(time.time() - self.started_at) if self.started_at else 0,
            }


class ServiceManager:
    def __init__(self, log, db=None):
        self.services = {}
        self.log = log
        self.db = db

    def register(self, name, target, interval=0, daemon=True, description="", autostart=False):
        if name in self.services:
            return False, "服务已存在"
        svc = Service(name, target, interval, daemon, description)
        self.services[name] = svc
        if autostart:
            svc.start()
        return True, "已注册"

    def unregister(self, name):
        if name not in self.services:
            return False, "服务不存在"
        self.services[name].stop()
        del self.services[name]
        return True, "已移除"

    def start(self, name):
        svc = self.services.get(name)
        if not svc:
            return False, "服务不存在"
        ok, msg = svc.start()
        self.log.info(f"服务 {name}: {msg}")
        return ok, msg

    def stop(self, name):
        svc = self.services.get(name)
        if not svc:
            return False, "服务不存在"
        ok, msg = svc.stop()
        self.log.info(f"服务 {name}: {msg}")
        return ok, msg

    def restart(self, name):
        svc = self.services.get(name)
        if not svc:
            return False, "服务不存在"
        ok, msg = svc.restart()
        self.log.info(f"服务 {name}: {msg}")
        return ok, msg

    def start_all(self):
        for name, svc in self.services.items():
            if svc.status != "running":
                svc.start()
                self.log.info(f"启动服务: {name}")

    def stop_all(self):
        for name, svc in self.services.items():
            if svc.status == "running":
                svc.stop()
                self.log.info(f"停止服务: {name}")

    def list(self):
        return [svc.info() for svc in self.services.values()]

    def get(self, name):
        svc = self.services.get(name)
        return svc.info() if svc else None

    def auto_heal(self):
        """检查并拉起异常停止的服务。"""
        healed = []
        for name, svc in self.services.items():
            if svc.status != "running" and svc.errors < 100:
                svc.start()
                healed.append(name)
                self.log.warn(f"自动拉起服务: {name}")
                if self.db:
                    self.db.event("service", f"自动拉起 {name}")
        return healed
