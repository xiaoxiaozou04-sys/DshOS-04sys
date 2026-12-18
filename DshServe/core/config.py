"""DshOS Server · 配置模块：支持 JSON 配置、默认值合并、环境变量覆盖、热重载。"""
import os
import json
import threading

_DEFAULT = {
    "server": {
        "host": "0.0.0.0",
        "port": 8326,
        "threads": 8,
        "name": "DshOS Server",
        "debug": False,
        "gzip": True,
        "cors": True,
    },
    "security": {
        "secret": "dshos-change-me-in-production",
        "token_ttl": 3600,
        "max_login_attempts": 5,
        "bcrypt_rounds": 12,
    },
    "paths": {
        "data": "data",
        "logs": "data/logs",
        "web": "web",
    },
    "log": {
        "level": "INFO",
        "file": "data/server.log",
        "max_bytes": 10485760,
        "backup_count": 3,
    },
}

# 环境变量覆盖映射：DSHOS_PORT -> server.port
_ENV_MAP = {
    "DSHOS_HOST": ("server", "host"),
    "DSHOS_PORT": ("server", "port"),
    "DSHOS_DEBUG": ("server", "debug"),
    "DSHOS_SECRET": ("security", "secret"),
    "DSHOS_LOGLEVEL": ("log", "level"),
}


def _deep_merge(base, override):
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class Config:
    def __init__(self, path=None):
        self.path = path or os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.json")
        self._lock = threading.RLock()
        self._data = dict(_DEFAULT)
        self._mtime = 0
        self.load()

    def load(self):
        with self._lock:
            data = json.loads(json.dumps(_DEFAULT))  # deep copy
            if os.path.exists(self.path):
                try:
                    with open(self.path, encoding="utf-8") as f:
                        data = _deep_merge(data, json.load(f))
                except Exception:
                    pass
            # 环境变量覆盖
            for env, (section, key) in _ENV_MAP.items():
                if env in os.environ:
                    val = os.environ[env]
                    if key in ("port",):
                        val = int(val)
                    elif key in ("debug",):
                        val = val.lower() in ("1", "true", "yes")
                    data.setdefault(section, {})[key] = val
            self._data = data
            self._mtime = os.path.getmtime(self.path) if os.path.exists(self.path) else 0
        return self

    def maybe_reload(self):
        if not os.path.exists(self.path):
            return False
        mtime = os.path.getmtime(self.path)
        if mtime != self._mtime:
            self.load()
            return True
        return False

    def get(self, key_path, default=None):
        with self._lock:
            node = self._data
            for part in key_path.split("."):
                if not isinstance(node, dict) or part not in node:
                    return default
                node = node[part]
            return node

    def set(self, key_path, value, persist=False):
        with self._lock:
            parts = key_path.split(".")
            node = self._data
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = value
            if persist:
                self.save()

    def save(self):
        with self._lock:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2)
            self._mtime = os.path.getmtime(self.path)

    def all(self):
        with self._lock:
            return json.loads(json.dumps(self._data))


config = Config()
