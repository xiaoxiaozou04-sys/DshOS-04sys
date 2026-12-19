# 🐋 DshOS Workstation

> Linux 工作站发行版 · 自带内核优化、Nginx、SQLite 与完整工具链 · 自动识别 arm64 / x86_64（不支持 32 位）。

由大肥鱼（BigFatFish）制作 · Powered by DSH。这是 DshOS Server 的"工作站升级版"：从纯 Python 服务器，扩展到一套可安装到任意 Linux 发行版（Ubuntu / Debian / Fedora / Arch / Alpine）的工作站系统，集成真实系统工具、反向代理、内核调优与 Web IDE 面板。

---

## 与 Server 版的区别

| 能力 | Server 版 | Workstation 版 |
| --- | --- | --- |
| 定位 | 纯 Python 零依赖服务器 | 可安装 Linux 工作站发行版 |
| 架构 | 不限 | **仅 arm64 / x86_64，拒绝 32 位** |
| Linux 内核 | 不感知 | sysctl 参数优化 + limits 调优 |
| Web 服务 | 内置 Python HTTP | 内置 HTTP + **Nginx 反向代理** |
| 数据库 | SQLite（KV/指标） | SQLite（KV/事件/**异步任务**） + 直查 API |
| 文件管理 | 无 | **文件树 / 读写 / 上传 / 搜索 / 删除** |
| 命令执行 | 同步 exec | **异步 Shell 任务队列**（4 worker） |
| 系统工具 | ping/exec | **Nginx/SQLite/curl/git/gcc/vim/tmux/htop/jq…** 探测与调用 |
| 插件 | 无 | **动态插件系统**（启用/禁用/加载） |
| 面板 | 监控仪表盘 | **Web IDE**（文件树+编辑器+终端+工具链+监控） |

---

## 支持的架构

自动识别，只支持 64 位：

- `aarch64` / `arm64` → arm64
- `x86_64` / `amd64` → x86_64

**明确拒绝**：`i386/i486/i586/i686/x86/armv6l/armv7l/armv8l/...` 等一切 32 位。安装器第一道门就会拒绝并用 `getconf LONG_BIT` 交叉验证。

---

## 一键安装

在一台 64 位 Linux（真机 / 虚拟机 / 云主机）上：

```bash
tar xzf DshOS-Workstation-1.0.0.tar.gz
cd Workstation
sudo bash install.sh
```

安装器会自动：
1. 识别架构（arm64 / x86_64），拒绝 32 位
2. 识别包管理器（apt / dnf / yum / pacman / apk）
3. 安装 Nginx、SQLite、编译器、git、vim、tmux、htop、jq 等工具链
4. 部署程序到 `/opt/dshos-workstation`
5. 写入 `/etc/sysctl.d/99-dshos-workstation.conf` 内核优化参数
6. 配置 Nginx 反向代理（80 → 8400）
7. 注册 systemd 服务 `dshos-workstation.service`

> 改安装目录：`DSHOS_HOME=/your/path sudo bash install.sh`

## 手动启动

```bash
python3 /opt/dshos-workstation/bin/dshos-ws.py --host 0.0.0.0 --port 8400
```

面板： `http://<主机IP>/panel`（走 Nginx）或 `http://<主机IP>:8400/panel`（直连）

---

## 内核优化

`lib/tune.py` 生成 `/etc/sysctl.d/99-dshos-workstation.conf`，含：

- **网络**：somaxconn=65535、tcp_max_syn_backlog=65535、TW 复用、端口范围、BBR 拥塞控制
- **文件**：file-max=2097152、inotify watches=524288
- **内存**：swappiness=10、dirty ratio、max_map_count=262144
- **共享内存**：shmmax/shmall（SQLite/数据库友好）

`/etc/security/limits.d/99-dshos-workstation.conf` 把 nofile 提到 1048576。

删除这两个文件即可恢复系统默认。

---

## API 一览

| 分类 | 端点 |
| --- | --- |
| 系统 | `GET /api/system/info` `/api/system/health` |
| 内核 | `GET /api/kernel/params` |
| 工具链 | `GET /api/tools/list` `POST /api/tools/run` |
| 文件 | `GET /api/files/list` `/read` `/search`，`POST /write` `/mkdir`，`DELETE /delete` |
| 任务 | `POST /api/jobs/submit` `GET /api/jobs` `/api/jobs/<id>` |
| 插件 | `GET /api/plugins` `POST /api/plugins/<name>/<action>` |
| 数据库 | `POST /api/sql/query`（仅 SELECT） |
| 事件 | `GET /api/events` |

工具白名单：`nginx sqlite3 curl git python3 gcc make vim tmux htop jq tree rsync systemctl uname sysctl`。

---

## 自检

```bash
python3 scripts/selftest.py
```

覆盖：架构检测（含拒绝 32 位）、语法编译、模块导入、DB/文件/工具组件、端到端 API（健康/信息/工具/面板）。已验证 25 项全通过。

---

## 目录结构

```
Workstation/
├── VERSION
├── install.sh                 # 一键安装器
├── bin/dshos-ws.py            # 主控程序
├── lib/
│   ├── arch.py                # 架构识别（arm64/x86_64，拒绝32位）
│   ├── http_server.py         # 轻量 HTTP 服务器
│   ├── tune.py                # 内核参数优化
│   └── ws_core.py             # 日志/DB/插件/任务队列/文件/工具链
├── etc/nginx-dshos.conf       # Nginx 反向代理配置
├── systemd/*.service          # systemd 服务
├── web/index.html             # Web IDE 面板
├── plugins/                   # 插件目录
├── workspace/                 # 默认工作区
├── data/                      # 数据库与日志
└── scripts/selftest.py        # 自检
```

---

🐋 Powered by [DeepSeek Harness](https://github.com/deepseek-ai/DeepSeek-Harness)。
