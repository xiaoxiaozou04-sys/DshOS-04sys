"""DshOS Server · 认证模块：PBKDF2 密码哈希、会话令牌、角色权限、登录限流。"""
import os
import json
import time
import hmac
import hashlib
import secrets
import threading


class Auth:
    ROLES = {"guest": 0, "user": 1, "admin": 2, "root": 3}

    def __init__(self, db, config, log):
        self.db = db
        self.config = config
        self.log = log
        self.secret = config.get("security.secret", "dshos-secret").encode()
        self.ttl = int(config.get("security.token_ttl", 3600))
        self.max_attempts = int(config.get("security.max_login_attempts", 5))
        self._sessions = {}   # token -> {user, role, expires}
        self._failed = {}     # ip -> [count, lock_until]
        self._lock = threading.RLock()
        self._ensure_bootstrap()

    # ---- 密码 ----
    @staticmethod
    def hash_password(password, salt=None):
        salt = salt or secrets.token_hex(16)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 120000)
        return f"pbkdf2_sha256${salt}${dk.hex()}"

    @staticmethod
    def verify_password(password, stored):
        try:
            algo, salt, digest = stored.split("$")
            if algo != "pbkdf2_sha256":
                return False
            dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 120000)
            return hmac.compare_digest(dk.hex(), digest)
        except Exception:
            return False

    def _ensure_bootstrap(self):
        if not self.db.one("SELECT id FROM users LIMIT 1"):
            self.create_user("admin", "admin123", "root")
            self.log.warn("首次启动：已创建默认账号 admin / admin123（请尽快修改）")

    # ---- 用户 ----
    def create_user(self, username, password, role="user"):
        if self.db.one("SELECT id FROM users WHERE username=?", (username,)):
            return False, "用户已存在"
        if role not in self.ROLES:
            return False, "无效角色"
        self.db.execute("INSERT INTO users(username,password,role,created) VALUES(?,?,?,?)",
                        (username, self.hash_password(password), role, time.time()))
        self.db.event("auth", f"创建用户 {username} ({role})")
        return True, "创建成功"

    def delete_user(self, username):
        self.db.execute("DELETE FROM users WHERE username=?", (username,))
        self.db.event("auth", f"删除用户 {username}")
        return True, "已删除"

    def change_password(self, username, new_password):
        self.db.execute("UPDATE users SET password=? WHERE username=?",
                        (self.hash_password(new_password), username))
        return True, "密码已更新"

    def list_users(self):
        return self.db.query("SELECT id,username,role,created,last_login FROM users ORDER BY id")

    # ---- 会话 ----
    def _sign(self, data):
        return hmac.new(self.secret, data.encode(), hashlib.sha256).hexdigest()

    def login(self, username, password, ip="unknown"):
        with self._lock:
            rec = self._failed.get(ip, [0, 0])
            if rec[1] > time.time():
                return None, f"登录已锁定，请 {int(rec[1]-time.time())} 秒后重试"
            user = self.db.one("SELECT * FROM users WHERE username=?", (username,))
            ok = user and self.verify_password(password, user["password"])
            if not ok:
                rec[0] += 1
                if rec[0] >= self.max_attempts:
                    rec[1] = time.time() + 60
                    rec[0] = 0
                self._failed[ip] = rec
                self.log.warn(f"登录失败: {username} from {ip}")
                return None, "用户名或密码错误"
            self._failed.pop(ip, None)
            self.db.execute("UPDATE users SET last_login=? WHERE id=?", (time.time(), user["id"]))
            token = secrets.token_urlsafe(32)
            self._sessions[token] = {
                "user": username, "role": user["role"],
                "expires": time.time() + self.ttl,
                "sig": self._sign(token),
            }
            self.db.event("auth", f"用户登录 {username} from {ip}")
            return {"token": token, "user": username, "role": user["role"],
                    "expires": time.time() + self.ttl}, None

    def verify_token(self, token):
        if not token:
            return None
        with self._lock:
            s = self._sessions.get(token)
            if not s:
                return None
            if s["expires"] < time.time():
                self._sessions.pop(token, None)
                return None
            if not hmac.compare_digest(s["sig"], self._sign(token)):
                return None
            return {"user": s["user"], "role": s["role"]}

    def logout(self, token):
        with self._lock:
            return self._sessions.pop(token, None) is not None

    def require(self, token, role="user"):
        ident = self.verify_token(token)
        if not ident:
            return None, "未登录或令牌已过期"
        if self.ROLES.get(ident["role"], 0) < self.ROLES.get(role, 1):
            return None, "权限不足"
        return ident, None

    def cleanup(self):
        now = time.time()
        with self._lock:
            for t in [t for t, s in self._sessions.items() if s["expires"] < now]:
                self._sessions.pop(t, None)

    def session_count(self):
        with self._lock:
            return len(self._sessions)
