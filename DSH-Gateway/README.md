# 🐋 DSH Gateway Connector (dshgw)

> 比老的 `dshg.py` 终端客户端更强的 DSH 网关连接器：多后端故障转移、熔断、健康检查、OpenAI 兼容代理、Web 统计面板。纯 Python 标准库，零外部依赖。

由大肥鱼（BigFatFish）制作 · Powered by DSH。

---

## 比 dshg.py 强在哪

| 能力 | dshg.py（老） | dshgw（新） |
| --- | --- | --- |
| 后端 | 单个 URL | **多后端集群 + 权重负载均衡** |
| 故障处理 | 报错退出 | **自动故障转移 + 指数退避重试** |
| 熔断 | 无 | **失败累计熔断 + 冷却窗口 + 复位** |
| 健康检查 | 无 | `health` 命令批量探测 `/models` |
| 统计 | 无 | 请求/成功/失败/故障转移 + 每后端延迟，**Web 面板** |
| 服务模式 | 只有终端 REPL | **OpenAI 兼容代理服务**（`/v1/*`）+ Web 面板 |
| 配置 | 单份 config | 多后端配置 + 环境变量 key + 热重载 |
| 日志 | 终端输出 | 文件日志 + 内存环形缓冲 + 面板查看 |

---

## 核心特性

- **多后端故障转移**：请求失败自动切到下一个可用后端，权重控制流量分配
- **指数退避重试**：`retry_base * 2^n` + 随机抖动，避免雪崩
- **熔断器**：单后端连续失败 5 次熔断，冷却 2^n 秒（上限 300s），可手动复位
- **健康检查**：`dshgw health` 或面板按钮，探测所有后端 `/models`
- **OpenAI 兼容代理**：本机起 `/v1/chat/completions` + `/v1/models`，任何 OpenAI 客户端可直接接
- **Web 统计面板**：`/panel` 实时看总览、后端状态、请求日志，3 秒刷新
- **统计**：总请求/成功/失败/故障转移次数，每后端请求/成功/失败/延迟

---

## 用法

```bash
cd /sdcard/Download/DSH-Go/DshOS/DSH-Gateway

# 查看集群状态与统计
python3 bin/dshgw.py status

# 健康检查所有后端
python3 bin/dshgw.py health

# 列出网关模型
python3 bin/dshgw.py models

# 单条聊天 / 交互模式
python3 bin/dshgw.py chat -m "你好"
python3 bin/dshgw.py chat

# 启动代理服务（OpenAI 兼容 + Web 面板）
python3 bin/dshgw.py serve --port 8410
# 面板: http://<主机>:8410/panel
# API:  http://<主机>:8410/v1/chat/completions

# 打印配置 / 自检
python3 bin/dshgw.py config
python3 bin/dshgw.py selftest
```

`--config` 可指定配置文件路径（默认 `config.json`）。

---

## 配置

`config.json`：

```json
{
  "model": "",
  "backends": [
    {"name": "dsh-primary", "url": "http://10.0.2.2:8326/v1",
     "key": "xxx", "weight": 3, "timeout": 180},
    {"name": "dsh-backup", "url": "http://127.0.0.1:8326/v1",
     "key": "", "weight": 1, "timeout": 120}
  ]
}
```

- `url`：自动补 `http://` 和 `/v1`
- `key`：Bearer 密钥；支持环境变量覆盖（`DSHG_URL` / `DSHG_KEY`）
- `weight`：负载均衡权重，越大越容易被选中
- `timeout`：请求超时秒数

改完配置后，面板点「重载配置」或 `POST /reload` 即可热加载。

---

## API（代理服务）

| 端点 | 说明 |
| --- | --- |
| `GET /health` | 服务存活 |
| `GET /status` | 集群状态与统计 |
| `GET /health/backends` | 批量健康检查 |
| `POST /reset` | 复位所有熔断器 |
| `POST /reload` | 热重载配置 |
| `GET /logs` | 请求日志（环形缓冲） |
| `GET /config` | 脱敏配置 |
| `GET /v1/models` | OpenAI 兼容模型列表 |
| `POST /v1/chat/completions` | OpenAI 兼容聊天（流式/非流式） |
| `GET /panel` | Web 统计面板 |

---

## systemd

```bash
cp systemd/dshgw.service /etc/systemd/system/
systemctl enable --now dshgw
```

---

## 自检

```bash
python3 scripts/selftest.py
```

用本地 mock 后端验证：URL 规范化、熔断/复位、模型拉取、故障转移、健康检查、代理端点、CLI 语法。**21 项全通过**。

---

## 目录结构

```
DSH-Gateway/
├── bin/dshgw.py          # CLI 主程序
├── lib/
│   ├── gateway.py        # 核心客户端（故障转移/熔断/重试/健康/统计）
│   ├── proxy.py          # OpenAI 兼容代理 + Web 面板
│   └── httpx.py          # 轻量 HTTP 服务 + 日志
├── config.json           # 多后端配置
├── systemd/dshgw.service
├── scripts/selftest.py   # 自检
└── data/                 # 日志
```

---

🐋 Powered by [DeepSeek Harness](https://github.com/deepseek-ai/DeepSeek-Harness)。
