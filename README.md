# week1_llm_cli

一个基于 Python 的 OpenAI-compatible LLM 命令行工具。项目采用清晰的分层架构，涵盖 `.env` 安全配置管理、通用 HTTP 客户端、同步/异步 LLM 调用、JSON 对话历史持久化、Rich 终端 Markdown 渲染、分层异常处理以及离线 Mock 单元测试套件。

- 📖 **完整 API 文档**：[docs/API.md](docs/API.md)
- 🏛️ **架构设计与 Mermaid 图表**：[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

---

## 核心功能

- **兼容 OpenAI 协议**：支持 DeepSeek、OpenAI、Qwen、GLM 等所有 OpenAI-compatible `/v1/chat/completions` 接口
- **交互式 CLI 与 Rich 渲染**：支持终端面板、表格帮助与 Markdown 代码块高亮输出
- **多轮对话持久化**：基于本地 JSON 文件自动保存上下文，支持最大条数限制（默认 100 条），防止上下文无限膨胀
- **内置快捷命令**：支持 `/help`、`/history`、`/clear`、`/retry`、`/exit` 及其短别名
- **同步与异步双模式**：`LLMClient` 同时提供 `chat` / `chat_with_history` 与 `async_chat` / `async_chat_with_history`，支持 `asyncio.gather()` 并发调用
- **分层异常与重试判定**：统一区分认证（401/403）、模型不存在（404）、限流（429）、服务端错误（5xx）、网络/超时与内容安全拦截（`content_filter`），并提供 `should_retry()` 策略函数
- **密钥脱敏保护**：`AppConfig.__repr__` 与 401 报错信息自动对 API Key 脱敏，不泄露完整密钥

---

## 架构概览

```mermaid
flowchart LR
    User["终端用户"] --> Main["app/main.py<br/>CLI 编排 & Rich 渲染"]
    Main --> Config["app/config.py<br/>.env 配置与脱敏"]
    Main --> History["app/history.py<br/>JSON 历史持久化"]
    Main --> LLM["app/llm_client.py<br/>同步/异步 LLMClient"]
    LLM --> Exceptions["app/exceptions.py<br/>统一异常体系"]
    APIClient["app/api_client.py<br/>通用 HTTP 客户端"] --> Exceptions
    LLM --> Remote["OpenAI-compatible API<br/>/v1/chat/completions"]
```

> 更多时序图、异常类图与请求流水线图请参阅 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

---

## 技术栈

| 技术 | 用途 |
| --- | --- |
| Python 3.11+ | 运行环境（已在 Python 3.13 验证） |
| `httpx` | 同步/异步 HTTP 客户端与连接池管理 |
| `python-dotenv` | `.env` 配置文件加载 |
| `rich` | 终端面板、表格与 Markdown 渲染 |
| `pytest` | 单元测试、边界条件参数化测试与离线 Mock 验证 |

---

## 快速启动

### 1. 创建并激活虚拟环境

Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. 安装依赖

```powershell
python -m pip install -r requirements.txt
```

### 3. 配置环境变量

```powershell
Copy-Item .env.example .env
```

编辑 `.env`（请勿将 `.env` 提交到 Git）：

```dotenv
LLM_API_KEY=your-api-key
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-chat
```

客户端会自动向 `{LLM_BASE_URL}/v1/chat/completions` 发起请求（自动兼容末尾是否带 `/`）。

### 4. 启动交互式 CLI

```powershell
$env:PYTHONIOENCODING="utf-8"
python .\app\main.py
```

---

## CLI 内置命令

| 命令 | 别名 | 说明 |
| --- | --- | --- |
| `/help` | `/?` | 查看可用命令列表 |
| `/history` | `/h` | 查看最近 10 条对话历史（单条超 80 字符自动截断） |
| `/clear` | `/c` | 清空本地 `data/history.json` |
| `/retry` | `/r` | 以 `temperature=0.2` 重试上一次因网络、超时或限流失败的请求 |
| `/exit` | `/quit`, `/q` | 退出程序并关闭 HTTP 连接池 |

---

## 项目结构

```text
week1_llm_cli/
├── app/
│   ├── __init__.py          # 核心包说明
│   ├── config.py            # .env 配置加载、AppConfig 与 API Key 脱敏
│   ├── exceptions.py        # 统一异常层级与 should_retry 重试策略
│   ├── history.py           # 对话历史 JSON 持久化与条数上限控制
│   ├── api_client.py        # 通用同步 HTTP 客户端封装 (APIClient / APIResponse)
│   ├── llm_client.py        # OpenAI-compatible 同步/异步 LLM 客户端
│   ├── main.py              # 交互式 CLI 入口与主循环编排
│   ├── timer.py             # @timer 同步/异步耗时统计装饰器
│   ├── test_llm.py          # 多轮对话手动演示脚本
│   ├── rich_test.py         # Rich Markdown 渲染示例脚本
│   └── test.py              # asyncio + httpx 并发请求示例脚本
├── docs/
│   ├── API.md               # 完整模块 API 文档
│   └── ARCHITECTURE.md      # 架构设计与 Mermaid 图表
├── tests/
│   ├── conftest.py          # 共享 pytest fixtures 与路径配置
│   ├── mocks.py             # 集中管理的 Mock 响应工厂与边界测试样本
│   ├── test_config.py       # config.py 单元与边界测试
│   ├── test_exceptions.py   # exceptions.py 异常层级与重试策略测试
│   ├── test_history.py      # history.py 读写、限流、损坏 JSON 与 IO 异常测试
│   ├── test_api_client.py   # api_client.py HTTP 方法与异常转换测试
│   ├── test_llm_client.py   # llm_client.py 同步/异步、校验、状态码与畸形响应测试
│   ├── test_main.py         # main.py 命令、历史展示、重试循环与资源清理测试
│   └── test_timer.py        # timer.py 同步/异步装饰器与异常透传测试
├── notes/                   # 学习总结与面试 Q&A 笔记
├── .env.example             # 环境变量模板
├── .gitignore
├── requirements.txt
└── README.md
```

---

## 测试与 Mock 策略

运行完整离线测试套件：

```powershell
.\.venv\Scripts\python.exe -m pytest .\tests -v
```

测试设计原则：
1. **完全离线、零额度消耗**：通过 `tests/mocks.py` 构造 `httpx.Response`、同步 `Client.post/request` Mock 与异步 `AsyncClient` 上下文管理器 Mock。
2. **文件与环境隔离**：所有 `.env` 与 `history.json` 测试均基于 `tmp_path` 与 `monkeypatch`，绝不读写真实 `.env` 或项目 `data/` 目录。
3. **边界条件覆盖**：覆盖空文件/空白文件、损坏 JSON、非数组 JSON、API Key 长度边界（12 vs 13）、`max_entries <= 0`、HTTP 状态码 302/400/401/403/404/429/500/503、`finish_reason=length/content_filter`、畸形响应结构、网络/超时异常链以及 CLI 异常恢复流程。

检查敏感文件是否被正确忽略：

```powershell
git status --short --ignored
```

`.env`、`.venv/`、`__pycache__/` 与 `data/` 应被 `.gitignore` 忽略，`.env.example` 可正常纳入版本控制。

---

## 安全与已知限制

- **密钥安全**：API Key 仅从环境变量读取，不写入代码或历史文件；打印 `AppConfig` 及 401 报错时自动脱敏。
- **存储方式**：当前使用本地 JSON 文件保存历史，适合单用户 CLI；多用户或高并发场景可替换为 SQLite / PostgreSQL。
- **异步客户端生命周期**：当前 `async_chat_with_history` 每次调用创建临时 `httpx.AsyncClient`；在高并发服务化场景中可升级为持久化异步连接池。
