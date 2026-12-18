# 🐋 DshOS Server

> 一套能真正跑起来的服务器系统 —— 纯 Python 标准库、零外部依赖、功能拉满。

由大肥鱼（BigFatFish）制作 · Powered by DSH。不是玩具 demo：多线程 HTTP 服务器、用户认证与权限、SQLite 数据库、实时监控、后台服务管理、cron 定时任务、KV 存储、Web 仪表盘、命令行工具一应俱全，装完即跑。

---

## ✨ 特性一览

| 模块 | 能力 |
| --- | --- |
| 🌐 HTTP 服务器 | 多线程、路由装饰器（含 `<参数>`）、中间件、静态文件、gzip 压缩、CORS、自定义错误页 |
| 🔐 认证权限 | PBKDF2 密码哈希（12万次迭代）、Bearer 令牌、4 级角色（guest/user/admin/root）、登录限流锁定 |
| 🗄️ 数据库 | SQLite + WAL、线程安全、KV 存储、指标表、事件表 |
| 📊 实时监控 | CPU / 内存 / 磁盘 / 网络 / 负载 / 进程数，环形历史 + 数据库持久化，psutil 可选增强 |
| ⚙️ 服务管理 | 后台服务注册/启停/重启、运行状态、自动拉起（auto-heal） |
| ⏰ 定时任务 | cron 五字段表达式（分 时 日 月 周）+ 延时任务 |
| 📜 日志系统 | 分级日志、文件轮转、内存环形缓冲供面板实时查看 |
| 🖥️ Web 面板 | 鲸鱼蓝仪表盘，实时曲线、服务/任务/KV/事件/日志，2 秒自动刷新 |
| 🛠️ CLI 工具 | `dshctl` 一条命令管理系统，登录令牌本地保存 |
| 🧰 工具 API | ping、远程命令执行（root） |

---

## 🚀 快速开始

```bash
cd /sdcard/Download/DSH-Go/DshOS/server

# 自检（确认所有模块可用）
python3 selftest.py

# 启动（默认 0.0.0.0:8326）
bash start.sh

# 或指定端口
python3 server.py --port 9000 --debug
```

启动后：

- **Web 面板**：http://127.0.0.1:8326/panel
- **API 文档**：http://127.0.0.1:8326/api （列出全部 35 个端点）
- **健康检查**：http://127.0.0.1:8326/api/system/health
- **默认账号**：`admin` / `admin123`（登录后请尽快改密码）

> 提示：手机 proot 环境下部分 `/proc` 接口受限，系统会自动降级采样，不影响运行。安装 `psutil` 可获得更详细监控（非必需）。

---

## 🛠️ CLI 用法（dshctl）

```bash
# 连接远程服务器
python3 dshctl.py --url http://127.0.0.1:8326 <命令>

# 登录（令牌保存到 data/token，之后命令自动携带）
python3 dshctl.py login admin admin123

# 常用命令
python3 dshctl.py status          # 系统状态
python3 dshctl.py health          # 健康检查
python3 dshctl.py metrics         # 当前指标
python3 dshctl.py info            # 详细信息
python3 dshctl.py me              # 当前身份

python3 dshctl.py service list              # 服务列表
python3 dshctl.py service heartbeat restart # 重启服务
python3 dshctl.py service heal              # 自动拉起异常服务

python3 dshctl.py job list                  # 定时任务
python3 dshctl.py job run minutely-snapshot # 手动执行任务

python3 dshctl.py kv set mykey '{"a":1}'    # 写 KV
python3 dshctl.py kv get mykey              # 读 KV
python3 dshctl.py kv list                   # 全部 KV

python3 dshctl.py user add alice pass123    # 建用户
python3 dshctl.py user list                 # 用户列表
python3 dshctl.py logs -n 50                # 查看日志
python3 dshctl.py events                    # 事件记录
python3 dshctl.py ping 8.8.8.8              # ping
python3 dshctl.py exec 'uptime'             # 远程执行（需 root）
python3 dshctl.py shutdown                  # 关闭服务器（需 root）
```

---

## 📡 API 一览

### 无需认证
| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/` | 服务信息 |
| GET | `/api` | API 端点列表 |
| GET | `/panel` | Web 仪表盘 |
| GET | `/api/system/health` | 健康检查 |
| GET | `/api/metrics/current` | 当前指标 |
| GET | `/api/metrics/history?n=60` | 历史曲线 |
| POST | `/api/auth/login` | 登录 |

### 需认证（Bearer Token）
| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | `/api/auth/me` | user | 当前身份 |
| POST | `/api/auth/logout` | user | 登出 |
| GET | `/api/system/info` | user | 系统详情 |
| GET | `/api/users` | admin | 用户列表 |
| POST | `/api/users` | admin | 创建用户 |
| DELETE | `/api/users/<username>` | admin | 删除用户 |
| GET/PUT/DELETE | `/api/kv[/<key>]` | user | KV 存储 |
| GET | `/api/services` | user | 服务列表 |
| POST | `/api/services/<name>/<action>` | admin | 服务启停 |
| GET | `/api/jobs` | user | 定时任务 |
| POST | `/api/jobs/<name>/<action>` | admin | 任务控制 |
| GET/DELETE | `/api/logs` | user/admin | 日志 |
| GET | `/api/events` | user | 事件 |
| POST | `/api/tools/ping` | user | ping |
| POST | `/api/tools/exec` | root | 执行命令 |
| PATCH | `/api/system/config` | admin | 改配置（持久化） |
| POST | `/api/system/shutdown` | root | 关闭服务器 |

调用示例：

```bash
# 登录拿 token
TOKEN=$(curl -s -X POST http://127.0.0.1:8326/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"admin123"}' | python3 -c 'import json,sys;print(json.load(sys.stdin)["token"])')

# 带 token 访问
curl -s http://127.0.0.1:8326/api/system/info -H "Authorization: Bearer $TOKEN"
```

---

## 📁 目录结构

```
server/
├── server.py          # 主程序入口
├── dshctl.py          # 命令行管理工具
├── api.py             # 全部 API 路由
├── config.json        # 配置文件（可热重载）
├── start.sh           # 启动脚本
├── selftest.py        # 自检
├── core/              # 核心模块
│   ├── config.py      # 配置（JSON + 环境变量覆盖）
│   ├── logger.py      # 日志（轮转 + 环形缓冲）
│   ├── db.py          # SQLite 封装
│   ├── monitor.py     # 系统监控
│   ├── auth.py        # 认证与权限
│   ├── services.py    # 服务管理
│   ├── scheduler.py   # 定时任务
│   └── http.py        # HTTP 框架
├── web/index.html     # Web 仪表盘
└── data/              # 运行时数据（数据库、日志、令牌）
```

---

## ⚙️ 配置

`config.json` 支持热重载。也可用环境变量覆盖：

| 环境变量 | 对应配置 |
| --- | --- |
| `DSHOS_HOST` | server.host |
| `DSHOS_PORT` | server.port |
| `DSHOS_DEBUG` | server.debug |
| `DSHOS_SECRET` | security.secret |
| `DSHOS_LOGLEVEL` | log.level |

改完 `config.json` 后调用 `POST /api/system/reload`（admin）即可生效。

**安全提示**：正式使用前请修改 `security.secret`，并修改默认 admin 密码。

---

## 🧩 扩展开发

在 `api.py` 里用装饰器加端点，零样板：

```python
@app.get("/api/hello/<name>")
def hello(req):
    return {"message": f"你好, {req.vars['name']}!"}

@app.post("/api/echo", auth=True, role="admin")
def echo(req):
    return req.json
```

注册后台服务：

```python
services.register("my-service", my_func, interval=10,
                  description="我的服务", autostart=True)
```

添加 cron 任务：

```python
scheduler.add("every-5min", "*/5 * * * *", my_func, "每5分钟")
```

---

## 📜 许可

见 [LICENSE](../LICENSE)。

---

**Powered by [dsh](https://github.com/deepseek-harness)** · 🐋 本鱼即系统，系统即本鱼。
