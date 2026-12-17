# RAG AI Service

Python AI 服务基于 FastAPI，当前版本提供配置加载和内部健康检查接口。

## 环境要求

- Python 3.12 或 3.13

## 本地启动

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
uvicorn ai_service.main:app --reload
```

启动后可访问：

- OpenAPI 文档：`http://127.0.0.1:8000/docs`
- 健康检查：`http://127.0.0.1:8000/internal/v1/health`

## 质量检查

```powershell
ruff check .
pytest
```

## 配置约定

服务配置使用 `AI_` 前缀的环境变量。`.env.example` 只保存占位配置，真实密钥不得提交到版本库。

内部接口统一置于 `/internal/v1` 下，响应采用 `success`、`data` 两层结构。后续数据库、向量检索和模型客户端配置将在对应功能接入时补充。

