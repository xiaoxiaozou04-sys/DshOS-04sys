"""DshOS Server · 日志模块：分级日志、文件轮转、环形缓冲（供面板实时查看）。"""
import os
import sys
import time
import threading
from collections import deque

LEVELS = {"DEBUG": 10, "INFO": 20, "WARN": 30, "ERROR": 40, "CRITICAL": 50}
_COLORS = {
    "DEBUG": "\033[2m", "INFO": "\033[36m", "WARN": "\033[33m",
    "ERROR": "\033[31m", "CRITICAL": "\033[1;31m",
}
_RESET = "\033[0m"


class Logger:
    def __init__(self, name="dshos", level="INFO", file=None, max_bytes=10485760,
                 backup_count=3, buffer_size=500, color=True):
        self.name = name
        self.level = LEVELS.get(str(level).upper(), 20)
        self.file = file
        self.max_bytes = max_bytes
        self.backup_count = backup_count
        self.color = color and sys.stdout.isatty()
        self._buf = deque(maxlen=buffer_size)
        self._lock = threading.RLock()
        if file:
            os.makedirs(os.path.dirname(file) or ".", exist_ok=True)

    def set_level(self, level):
        self.level = LEVELS.get(str(level).upper(), 20)

    def _log(self, level, msg, *args):
        if LEVELS.get(level, 20) < self.level:
            return
        text = msg % args if args else str(msg)
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{ts}] [{level:<8}] {text}"
        with self._lock:
            self._buf.append({"time": ts, "level": level, "message": text})
            stream = sys.stdout if level in ("DEBUG", "INFO") else sys.stderr
            c = _COLORS.get(level, "")
            print(f"{c}{line}{_RESET}" if self.color else line, file=stream, flush=True)
            if self.file:
                self._write_file(line)

    def _write_file(self, line):
        try:
            if os.path.exists(self.file) and os.path.getsize(self.file) >= self.max_bytes:
                for i in range(self.backup_count - 1, 0, -1):
                    src = f"{self.file}.{i}"
                    dst = f"{self.file}.{i+1}"
                    if os.path.exists(src):
                        os.replace(src, dst)
                os.replace(self.file, f"{self.file}.1")
            with open(self.file, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass

    def debug(self, msg, *a): self._log("DEBUG", msg, *a)
    def info(self, msg, *a): self._log("INFO", msg, *a)
    def warn(self, msg, *a): self._log("WARN", msg, *a)
    def warning(self, msg, *a): self.warn(msg, *a)
    def error(self, msg, *a): self._log("ERROR", msg, *a)
    def critical(self, msg, *a): self._log("CRITICAL", msg, *a)

    def tail(self, n=100, level=None):
        with self._lock:
            items = list(self._buf)
        if level:
            items = [x for x in items if LEVELS.get(x["level"], 20) >= LEVELS.get(level, 0)]
        return items[-n:]

    def clear(self):
        with self._lock:
            self._buf.clear()


log = Logger()
