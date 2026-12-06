# week1_llm_cli 架构设计文档

本文档使用 Mermaid 图表描述 `week1_llm_cli` 的模块分层、核心交互时序、异常继承体系与请求容错流程。

---

## 1. 系统分层与模块依赖图

`main.py` 仅负责 CLI 编排与终端渲染；配置管理、历史持久化、HTTP/LLM 客户端和统一异常层彼此解耦。

```mermaid
flowchart TD
    User["终端用户 (CLI / stdin)"] --> Main["app/main.py<br/>CLI 编排 & Rich 渲染"]

    subgraph Core["核心业务与基础设施层 (app/)"]
        Main --> Config["app/config.py<br/>AppConfig / .env 加载与脱敏"]
        Main --> History["app/history.py<br/>JSON 历史读写 & 条数限制"]
        Main --> LLMClient["app/llm_client.py<br/>同步/异步 LLMClient"]
        APIClient["app/api_client.py<br/>通用同步 APIClient"]
        Timer["app/timer.py<br/>@timer 同步/异步耗时统计"]

        LLMClient --> Config
        LLMClient --> Exceptions["app/exceptions.py<br/>统一异常体系 & should_retry"]
        APIClient --> Exceptions
        Main --> Exceptions
    end

    subgraph External["外部依赖与存储"]
        Config --> DotEnv[".env / 系统环境变量"]
        History --> HistoryJSON["data/history.json"]
        LLMClient --> HTTPX["httpx (Client / AsyncClient)"]
        APIClient --> HTTPX
        HTTPX --> Provider["OpenAI-compatible LLM API<br/>(/v1/chat/completions)"]
    end
```

---

## 2. 多轮对话与 `/retry` 容错时序图

展示一次完整的「用户输入 → 持久化 → LLM 请求 → 可重试错误 → `/retry` 恢复」流程。

```mermaid
sequenceDiagram
    actor User as 终端用户
    participant CLI as main.chat_loop
    participant Hist as history.py
    participant Client as LLMClient
    participant API as OpenAI-compatible API

    User->>CLI: 输入问题
    CLI->>Hist: save_message_with_limit("user", input, 100)
    Hist-->>CLI: 写入 data/history.json
    CLI->>Hist: build_messages_from_history()
    Hist-->>CLI: [system, ...历史消息]

    CLI->>Client: chat_with_history(messages)
    Client->>Client: _validate_messages(messages)
    Client->>API: POST /v1/chat/completions

    alt 发生临时错误 (429 / 网络 / 超时)
        API-->>Client: 429 RateLimit / ConnectError / Timeout
        Client-->>CLI: 抛出 RateLimitError / NetworkError / TimeoutError
        CLI->>CLI: 缓存 last_failed_messages = messages
        CLI-->>User: 提示错误，可输入 /retry 重试

        User->>CLI: 输入 /retry
        CLI->>Client: chat_with_history(last_failed_messages, temperature=0.2)
        Client->>API: POST /v1/chat/completions
        API-->>Client: 200 OK (choices[0].message.content)
        Client-->>CLI: 返回回答文本
        CLI->>Hist: save_message_with_limit("assistant", answer, 100)
        CLI->>CLI: 清空 last_failed_messages
        CLI-->>User: Rich Markdown 渲染输出
    else 致命配置错误 (401 / 403 / 404)
        API-->>Client: 401 / 403 / 404
        Client-->>CLI: 抛出 AuthenticationError / ModelError
        CLI-->>User: 输出诊断提示并退出循环
    else 请求成功 (200 OK)
        API-->>Client: 200 OK (JSON)
        Client->>Client: _parse_response(response)
        Client-->>CLI: 返回回答文本
        CLI->>Hist: save_message_with_limit("assistant", answer, 100)
        CLI-->>User: Rich Markdown 渲染输出
    end
```

---

## 3. 统一异常继承体系

所有网络与模型层异常均继承自 `APIError`，调用方可按需精确捕获或统一兜底。

```mermaid
classDiagram
    class Exception
    class ConfigError
    class HistoryError
    class APIError
    class NetworkError
    class TimeoutError
    class HTTPStatusError {
        +int status_code
        +str response_body
        +__str__() str
    }
    class JSONParseError
    class LLMError
    class AuthenticationError
    class RateLimitError
    class ModelError
    class ContentFilterError

    Exception <|-- ConfigError
    Exception <|-- HistoryError
    Exception <|-- APIError

    APIError <|-- NetworkError
    APIError <|-- TimeoutError
    APIError <|-- HTTPStatusError
    APIError <|-- JSONParseError
    APIError <|-- LLMError

    LLMError <|-- AuthenticationError
    LLMError <|-- RateLimitError
    LLMError <|-- ModelError
    LLMError <|-- ContentFilterError
```

---

## 4. `LLMClient` 请求处理与响应解析流水线

同步 (`chat_with_history`) 与异步 (`async_chat_with_history`) 共用请求构建、消息校验、状态码映射与响应解析逻辑。

```mermaid
flowchart LR
    In["输入 messages / params"] --> Validate["_validate_messages()<br/>校验类型与 role"]
    Validate -- 非法 --> ValErr["ValueError"]
    Validate -- 合法 --> Build["_build_request()<br/>拼接 URL / Bearer Header / Payload"]
    Build --> Send["httpx POST<br/>(Sync / Async)"]

    Send -- ConnectError / RequestError --> NetErr["NetworkError"]
    Send -- ConnectTimeout / ReadTimeout --> TimeErr["TimeoutError"]
    Send -- HTTP Response --> Status["_handle_error_status()"]

    Status -- "401 / 403" --> AuthErr["AuthenticationError"]
    Status -- "404" --> ModelErr["ModelError"]
    Status -- "429" --> RateErr["RateLimitError"]
    Status -- "其他非 2xx" --> HttpErr["HTTPStatusError"]
    Status -- "2xx" --> Parse["_parse_response()"]

    Parse -- 非法 JSON --> JsonErr["JSONParseError"]
    Parse -- 缺少 choices/message --> ShapeErr["LLMError"]
    Parse -- "finish_reason=content_filter" --> FilterErr["ContentFilterError"]
    Parse -- "finish_reason=length" --> Trunc["拼接截断警告后返回"]
    Parse -- "finish_reason=stop / None" --> OK["返回纯文本内容"]
```

---

## 5. 测试与 Mock 架构

测试套件位于 `tests/`，完全离线执行：

- **统一 Mock 数据源 (`tests/mocks.py`)**：集中提供 `.env` 样本、历史记录样本、标准 OpenAI 响应体工厂、错误状态响应、畸形响应体参数表以及异步 `AsyncClient` 上下文管理器 Mock。
- **共享 Fixtures (`tests/conftest.py`)**：统一配置 `sys.path`（确保扁平导入与 `app/` 一致，避免双路径导入导致的异常类对象不一致问题），提供 `sample_config`、`sample_messages`、`llm_client`、`sample_history_file`。
- **文件系统与终端隔离**：使用 `tmp_path` + `monkeypatch` 隔离 `.env` 与 `history.json`，使用 `Console(record=True)` 捕获并断言 Rich 终端输出。
