"""week1_llm_cli 核心模块 — LLM CLI 调用工具的业务与基础设施层。

本包提供：
- config: .env 配置读取与脱敏
- exceptions: 统一异常体系与重试策略
- history: 对话历史 JSON 持久化
- api_client: 通用同步 HTTP 客户端
- llm_client: OpenAI-compatible 同步/异步 LLM 客户端
- main: 交互式 CLI 入口
- timer: 同步/异步函数计时装饰器
"""
