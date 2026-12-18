"""DshOS Server · 定时任务模块：cron 风格调度（分 时 日 月 周）+ 延时任务。"""
import re
import time
import threading


class CronJob:
    def __init__(self, name, expr, func, description=""):
        self.name = name
        self.expr = expr
        self.func = func
        self.description = description
        self.fields = self._parse(expr)
        self.enabled = True
        self.last_run = None
        self.next_run = None
        self.runs = 0
        self.errors = 0
        self._lock = threading.RLock()

    @staticmethod
    def _parse(expr):
        parts = expr.strip().split()
        if len(parts) != 5:
            raise ValueError("cron 表达式需要 5 个字段: 分 时 日 月 周")
        fields = []
        for part in parts:
            vals = set()
            for seg in part.split(","):
                if seg == "*":
                    vals.update(range(0, 60))
                    continue
                step = 1
                if "/" in seg:
                    seg, step = seg.split("/")
                    step = int(step)
                if "-" in seg:
                    a, b = seg.split("-")
                    a, b = int(a), int(b)
                    vals.update(range(a, b + 1, step))
                else:
                    vals.add(int(seg))
            fields.append(vals)
        return fields

    def _match(self, tm):
        minute, hour, day, month, week = self.fields
        return (tm.tm_min in minute and tm.tm_hour in hour and
                tm.tm_mday in day and tm.tm_mon in month and
                (tm.tm_wday + 1) % 7 in week)

    def due(self, now=None):
        tm = (now or time.localtime())
        with self._lock:
            if not self.enabled:
                return False
            key = f"{tm.tm_year}-{tm.tm_mon}-{tm.tm_mday}-{tm.tm_hour}-{tm.tm_min}"
            if self.last_run == key:
                return False
            if self._match(tm):
                self.last_run = key
                return True
        return False

    def run(self):
        with self._lock:
            self.runs += 1
        return self.func()

    def info(self):
        with self._lock:
            return {"name": self.name, "expr": self.expr, "description": self.description,
                    "enabled": self.enabled, "last_run": self.last_run,
                    "runs": self.runs, "errors": self.errors}


class Scheduler:
    def __init__(self, log, db=None):
        self.jobs = {}
        self.delays = []  # (due_ts, func, name)
        self.log = log
        self.db = db
        self._running = False
        self._thread = None
        self._lock = threading.RLock()

    def add(self, name, expr, func, description="", autostart=False):
        if name in self.jobs:
            return False, "任务已存在"
        try:
            job = CronJob(name, expr, func, description)
        except ValueError as e:
            return False, str(e)
        self.jobs[name] = job
        if autostart:
            self.start()
        return True, "已添加"

    def remove(self, name):
        if name not in self.jobs:
            return False, "任务不存在"
        del self.jobs[name]
        return True, "已移除"

    def enable(self, name, on=True):
        job = self.jobs.get(name)
        if not job:
            return False, "任务不存在"
        job.enabled = on
        return True, "已" + ("启用" if on else "停用")

    def after(self, seconds, func, name="delayed"):
        self.delays.append((time.time() + seconds, func, name))
        return True, f"{seconds}秒后执行"

    def start(self):
        if self._running:
            return
        self._running = True

        def loop():
            while self._running:
                now = time.localtime()
                for job in list(self.jobs.values()):
                    try:
                        if job.due(now):
                            self.log.info(f"执行定时任务: {job.name}")
                            job.run()
                            if self.db:
                                self.db.event("cron", f"执行 {job.name}")
                    except Exception as e:
                        job.errors += 1
                        self.log.error(f"定时任务 {job.name} 出错: {e}")
                # 延时任务
                with self._lock:
                    due = [d for d in self.delays if d[0] <= time.time()]
                    self.delays = [d for d in self.delays if d[0] > time.time()]
                for _, func, name in due:
                    try:
                        func()
                    except Exception as e:
                        self.log.error(f"延时任务 {name} 出错: {e}")
                time.sleep(1)

        self._thread = threading.Thread(target=loop, daemon=True, name="scheduler")
        self._thread.start()
        self.log.info("定时调度器已启动")

    def stop(self):
        self._running = False

    def list(self):
        return [j.info() for j in self.jobs.values()]
