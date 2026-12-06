# week1_llm_cli API 文档

本文档完整记录 `app/` 目录下所有核心模块的公开类、函数、数据结构、异常体系及 CLI 命令约定。

> **导入约定**：`app/main.py` 与 `tests/conftest.py` 均将 `app/` 加入 `sys.path`，模块内部使用扁平导入（例如 `from config import get_config`、`from llm_client import LLMClient`）。

---

## 目录

1. [配置模块 (`config.py`)](#1-配置模块-configpy)
2. [异常体系模块 (`exceptions.py`)](#2-异常体系模块-exceptionspy)
3. [对话历史持久化模块 (`history.py`)](#3-对话历史持久化模块-historypy)
4. [通用 HTTP 客户端模块 (`api_client.py`)](#4-通用-http-客户端模块-api_clientpy)
5. [LLM 客户端模块 (`llm_client.py`)](#5-llm-客户端模块-llm_clientpy)
6. [CLI 编排入口模块 (`main.py`)](#6-cli-编排入口模块-mainpy)
7. [计时装饰器模块 (`timer.py`)](#7-计时装饰器模块-timerpy)

---

## 1. 配置模块 (`config.py`)

从 `.env` 文件与环境变量中读取类型安全的配置对象，并对 API Key 做日志脱敏。

### `class ConfigError(Exception)`
缺少 `.env` 文件或必填环境变量（`LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`）时抛出。

### `@dataclass class AppConfig`
| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `api_key` | `str` | LLM API 密钥（仅驻留内存） |
| `base_url` | `str` | OpenAI-compatible 服务根地址（如 `https://api.deepseek.com`） |
| `model` | `str` | 模型名称（如 `deepseek-chat`） |

- **`__repr__() -> str`**：自动隐藏 `api_key`。当 `len(api_key) > 12` 时仅展示前 8 位 + `****` + 后 4 位；否则统一输出 `"****"`。

### `get_config() -> AppConfig`
自动查找 `.env` 并解析配置。
- **查找顺序**：`Path.cwd() / ".env"` → 项目根目录 `Path(__file__).resolve().parent.parent / ".env"`。
- **环境变量优先级**：调用 `load_dotenv(env_path)`（默认不覆盖已存在的系统环境变量）。
- **异常**：
  - 未找到 `.env` 文件 → 抛出 `ConfigError`。
  - 任一必填变量缺失或为空字符串 → 抛出 `ConfigError`，消息中列出所有缺失项。

**示例：**
```python
from config import ConfigError, get_config

try:
    cfg = get_config()
    print(cfg)  # api_key 自动脱敏
except ConfigError as err:
    print(f"配置错误: {err}")
```

---

## 2. 异常体系模块 (`exceptions.py`)

统一定义网络层与 LLM 业务层异常，避免模块间重复声明与 `isinstance` 失效。

### 异常类列表

| 异常类 | 父类 | 语义说明 |
| --- | --- | --- |
| `APIError` | `Exception` | 所有 API 相关异常的基类 |
| `NetworkError` | `APIError` | 连接失败、DNS 解析失败、通用传输异常 |
| `TimeoutError` | `APIError` | 连接超时（`ConnectTimeout`）或读取响应超时（`ReadTimeout`） |
| `HTTPStatusError` | `APIError` | 非 2xx HTTP 状态码错误；包含 `status_code: int` 与 `response_body: str` 属性，`__str__` 最多展示前 200 字符 |
| `JSONParseError` | `APIError` | 响应体不是合法 JSON |
| `LLMError` | `APIError` | LLM API 业务异常基类（如响应结构缺失 `choices` / `message`） |
| `AuthenticationError` | `LLMError` | 认证或权限失败（HTTP 401 / 403） |
| `RateLimitError` | `LLMError` | 请求频率超限或额度不足（HTTP 429） |
| `ModelError` | `LLMError` | 模型名称或接口端点不存在（HTTP 404） |
| `ContentFilterError` | `LLMError` | 输出被内容安全策略拦截（`finish_reason == "content_filter"`） |

### `should_retry(error: BaseException) -> bool`
判断异常是否适合自动重试：
- 返回 `True`：`NetworkError`、`RateLimitError`、`HTTPStatusError` 且 `status_code >= 500`。
- 返回 `False`：`AuthenticationError`、`ModelError`、4xx `HTTPStatusError`、`TimeoutError`、`JSONParseError`、`ContentFilterError` 及其他未知异常。

---

## 3. 对话历史持久化模块 (`history.py`)

以 UTF-8 JSON 数组形式持久化本地对话历史，保留中文原字符（`ensure_ascii=False`）并附带 UTC ISO-8601 时间戳。

### 数据格式
```json
[
  {
    "role": "user",
    "content": "什么是 dataclass？",
    "timestamp": "2026-01-01T00:00:01+00:00"
  }
]
```

### `class HistoryError(Exception)`
文件读写权限异常（`OSError`）、JSON 语法损坏（`JSONDecodeError`）或顶层结构非数组时抛出，均通过 `raise ... from e` 保留异常链。

### 函数签名

| 函数 | 参数 | 返回值 | 说明 |
| --- | --- | --- | --- |
| `save_message(filepath, role, content)` | `filepath: Path`, `role: str`, `content: str` | `None` | 追加一条带 UTC 时间戳的消息；自动创建父目录 |
| `save_message_with_limit(filepath, role, content, max_entries=100)` | 同上 + `max_entries: int = 100` | `None` | 追加并仅保留最新 `max_entries` 条；`max_entries <= 0` 时抛出 `ValueError` |
| `load_messages(filepath)` | `filepath: Path` | `list[dict[str, Any]]` | 读取全部历史；文件不存在或为空白时返回 `[]` |
| `clear_history(filepath)` | `filepath: Path` | `None` | 清空记录并写入 `"[]"`，保留文件本身；父目录不存在时自动创建 |

---

## 4. 通用 HTTP 客户端模块 (`api_client.py`)

对 `httpx.Client` 的同步封装，复用连接池并将底层 `httpx` 异常统一转换为项目 `APIError` 体系。

### `@dataclass class APIResponse`
| 字段 / 方法 | 类型 | 说明 |
| --- | --- | --- |
| `status_code` | `int` | HTTP 状态码 |
| `headers` | `dict[str, str]` | 响应头字典 |
| `json_data` | `Any` | 解析后的 JSON（非 JSON 响应时为 `None`） |
| `raw_text` | `str` | 原始响应文本 |
| `json()` | `() -> Any` | 返回 `json_data` |

### `class APIClient`
- **`__init__(self, connect_timeout: float = 10.0, read_timeout: float = 30.0)`**：初始化连接池与超时配置。
- **上下文管理器**：支持 `with APIClient() as client:`，退出时自动调用 `close()`。
- **请求方法**：
  - `get(url: str, **kwargs) -> APIResponse`
  - `post(url: str, *, json: dict[str, Any] | None = None, data: Any = None, **kwargs) -> APIResponse`
  - `put(url: str, *, json: dict[str, Any] | None = None, **kwargs) -> APIResponse`
  - `delete(url: str, **kwargs) -> APIResponse`
- **异常映射**：
  - `httpx.ConnectError` / `httpx.RequestError` → `NetworkError`
  - `httpx.ConnectTimeout` / `httpx.ReadTimeout` → `TimeoutError`
  - `response.is_error`（4xx / 5xx）→ `HTTPStatusError`

---

## 5. LLM 客户端模块 (`llm_client.py`)

面向 OpenAI-compatible `/v1/chat/completions` 接口的同步与异步客户端。

### 常量
- `VALID_ROLES = {"system", "user", "assistant"}`
- `LLMClient.CHAT_ENDPOINT = "/v1/chat/completions"`
- `LLMClient._TIMEOUT = httpx.Timeout(90.0, connect=10.0)`

### `class LLMClient`
- **`__init__(self, config: AppConfig)`**：自动去除 `config.base_url` 末尾斜杠并创建同步 `httpx.Client`。
- **资源管理**：`close()` 及 `__enter__` / `__exit__`。

#### 核心方法

| 方法 | 签名 | 说明 |
| --- | --- | --- |
| `chat` | `(prompt: str, *, system: str \| None = None, temperature: float = 0.7, max_tokens: int = 2048) -> str` | 同步单轮对话 |
| `chat_with_history` | `(messages: list[dict[str, str]], *, temperature: float = 0.7, max_tokens: int = 2048) -> str` | 同步多轮对话 |
| `async_chat` | `async (prompt: str, *, system: str \| None = None, temperature: float = 0.7, max_tokens: int = 2048) -> str` | 异步单轮对话 |
| `async_chat_with_history` | `async (messages: list[dict[str, str]], *, temperature: float = 0.7, max_tokens: int = 2048) -> str` | 异步多轮对话 |

#### 消息校验规则 (`_validate_messages`)
在发请求前严格校验，不合法时抛出 `ValueError`：
1. `messages` 必须为非空 `list`。
2. 每条记录必须为包含 `"role"` 与 `"content"` 的 `dict`。
3. `role` 必须属于 `{"system", "user", "assistant"}`。
4. `content` 必须为 `str`（允许空字符串 `""`）。

#### 状态码与响应处理规则
- **HTTP 状态码映射**：`401`/`403` → `AuthenticationError`（401 错误信息自动脱敏 Key）；`404` → `ModelError`；`429` → `RateLimitError`；其他非 2xx → `HTTPStatusError`。
- **响应体解析**：
  - 非法 JSON → `JSONParseError`。
  - 缺少有效 `choices` / `message` 或 `content` 非字符串 → `LLMError`。
  - `finish_reason == "length"` → 在回复末尾附加截断警告文本。
  - `finish_reason == "content_filter"` → 抛出 `ContentFilterError`。

**示例（同步与异步）：**
```python
import asyncio
from config import get_config
from llm_client import LLMClient

cfg = get_config()

# 同步调用
with LLMClient(cfg) as client:
    reply = client.chat("用一句话解释异步 IO", system="回答简洁")
    print(reply)

# 异步并发调用
async def batch_ask() -> list[str]:
    with LLMClient(cfg) as client:
        return await asyncio.gather(
            client.async_chat("什么是 GIL？"),
            client.async_chat("什么是协程？"),
        )

print(asyncio.run(batch_ask()))
```

---

## 6. CLI 编排入口模块 (`main.py`)

仅负责终端 I/O 编排、命令分发、Rich 渲染与会话容错。

### 关键常量
- `HISTORY_FILE = PROJECT_ROOT / "data" / "history.json"`
- `MAX_HISTORY_ENTRIES = 100`
- `SYSTEM_PROMPT`：默认中文 Markdown 助手系统提示词

### 内置 CLI 命令

| 命令 | 别名 | 行为 |
| --- | --- | --- |
| `/help` | `/?` | 以 Rich 表格展示可用命令 |
| `/history` | `/h` | 展示最近 10 条历史记录，单条超过 80 字符自动截断加 `...` |
| `/clear` | `/c` | 清空本地 `history.json` |
| `/retry` | `/r` | 以 `temperature=0.2` 重试上一次因限流、网络或超时失败的请求 |
| `/exit` | `/quit`, `/q` | 退出交互循环并关闭客户端连接 |

### 公开函数
- `handle_command(command: str, cfg: AppConfig, client: LLMClient) -> bool`：处理 `/` 命令，返回 `False` 表示退出循环。
- `build_messages_from_history() -> list[dict[str, str]]`：拼装 `[system, ...history]`，自动过滤非法角色并剔除 `timestamp`；读取失败时降级为仅含 `SYSTEM_PROMPT` 的新会话。
- `chat_loop(cfg: AppConfig, client: LLMClient) -> None`：主交互循环；遇到 `AuthenticationError` / `ModelError` 终止循环，遇到 `RateLimitError` / `NetworkError` / `TimeoutError` 记录 `last_failed_messages` 供 `/retry` 重试。
- `main() -> None`：程序入口，加载配置、初始化 `LLMClient`，并在 `finally` 中保证 `client.close()`。

---

## 7. 计时装饰器模块 (`timer.py`)

提供 `@timer` 装饰器，同时支持同步函数与 `async def` 协程函数，执行完成后向标准输出打印耗时（单位：秒），并保持原函数名（`@wraps`）与异常透传。

```python
from timer import timer

@timer
def sync_task() -> int:
    return 42

@timer
async def async_task() -> int:
    return 42
```
