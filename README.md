# 投研报告与合同智能分析系统（RAG Research & Contract Analysis）

基于 **Java（Spring Boot 3.5）+ Python（FastAPI）+ Vue 3** 协同架构的金融租赁合同关键信息抽取（含 Human-in-the-loop 人工校对闭环）与投研报告智能生成系统。

> 本仓库为**工程代码仓库**；顶层纲领、架构设计、接口契约、垂直切片清单及协作红线统一维护在外层工作目录：
> - `../Project_Charter.md`（项目北极星目标与红线）
> - `../ARCHITECTURE.md`（系统架构、双 Schema 表结构与并发兜底）
> - `../SPEC.md`（REST/内部 API 契约、金融数值约定与验收标准）
> - `../CHECKLIST.md`（`T0`–`T7` 垂直切片进度清单）
> - `../AGENTS.md`（协作与修改确认规则）

---

## 一、核心业务链路与技术栈

### 两条业务主链路
1. **链路 A｜金融租赁合同关键信息抽取 + 人工校对闭环**：
   - 支持 `.docx`、文本版 PDF、扫描版 PDF（轻量 OCR，保留页码与位置块）。
   - **动态阈值分流**：短文档（默认 `<= 6000` 字）直接抽取；超阈值长文档切片向量化入库，执行 **`pgvector` 稠密召回 + `BM25` 稀疏召回 + RRF 融合排序**。
   - 输出字段值、原文页码、原文引用片段与置信度，经过 **双层护栏**（`Decimal` 金额/日期/必填规则校验 + 原文引用防幻觉核验）。
   - 人工校对修改通过 Java 事务同步写入修正审计日志，支持乐观锁防并发覆盖与确认锁定。
2. **链路 B｜投研报告智能生成**：
   - 自动解析标题大纲（或套用研报模板），按章节检索证据片段，生成带 `[p.X]` 引用的结构化 Markdown 投研报告并支持导出。

### 拍板技术栈与职责边界
| 模块 | 技术选型 | 职责与边界 |
| --- | --- | --- |
| **Java 后端 (`server/`)** | Java 21 + Spring Boot 3.5 + MyBatis-Plus + Flyway | 对外 `/api/v1/*` 业务 API、SHA-256 去重、MinIO 上传下载与补偿清理、Redis 幂等防重、有界线程池任务状态机、人工校对事务与审计；独占 PG `biz` schema |
| **Python 服务 (`ai-service/`)** | Python 3.12/3.13 + FastAPI + Pydantic v2 + psycopg | 对内 `/internal/v1/*` AI 能力接口、文档解析/OCR、向量切片与 `pgvector + BM25` 混合检索、DeepSeek Chat + DashScope Embedding（OpenAI 兼容解耦 + 离线 Mock）、双层护栏与离线 Eval；仅使用受限账号 `rag_ai` 访问 PG `ai` schema，**严禁接触 `biz` 业务表与 MinIO** |
| **Vue 前端 (`web/`)** | Vue 3.5 + Vite + TypeScript | 极简 3 页演示界面（文档与任务、左原文溯源+右字段校对、研报预览导出），仅访问 Java API |
| **云端中间件 (`deploy/`)** | PostgreSQL 16 (`pgvector`) + Redis 7 + MinIO | 单台云端 Linux 主机通过 Docker Compose 拉起，仅监听 `127.0.0.1`，开发期通过 SSH 隧道映射本机 |

---

## 二、仓库目录结构

```text
RAG_reseach_paper_generation/
├─ deploy/
│  ├─ docker-compose.yml       # 云端 PG16(pgvector) + Redis 7 + MinIO
│  └─ postgres/init.sql        # biz / ai 双 schema 与 rag_java / rag_ai 权限隔离
├─ server/                     # Java Spring Boot 业务后端 (:8080)
├─ ai-service/                 # Python FastAPI AI 服务 (:8000) + eval/
├─ web/                        # Vue 3 极简演示前端 (:5173)
├─ .env.example                # 统一环境变量占位示例（严禁提交真实 .env）
├─ .gitignore
└─ README.md
```

---

## 三、开发与启动指南

### 1. 云端基础设施启动（云端 Linux 主机）
将 `deploy/` 目录与配置好的 `.env` 上传至云端主机（先替换 `deploy/postgres/init.sql` 与 `.env` 中的 `CHANGE_ME_*` 占位密码）：

```bash
cd deploy
docker compose --env-file ../.env up -d
docker compose ps
```

### 2. 本机 Windows 开启 SSH 端口转发隧道
在本地 PowerShell 保持以下隧道打开，使本机代码像访问本地 Docker 一样直连 `127.0.0.1`：

```powershell
ssh -N `
  -L 5432:127.0.0.1:5432 `
  -L 6379:127.0.0.1:6379 `
  -L 9000:127.0.0.1:9000 `
  -L 9001:127.0.0.1:9001 `
  <user>@<cloud-host-ip>
```

### 3. 本地启动与验证三端服务

- **Java 后端 (`server/`)**：
  ```powershell
  cd server
  .\mvnw.cmd test
  .\mvnw.cmd spring-boot:run
  # 健康检查：http://127.0.0.1:8080/api/v1/health
  ```
- **Python AI 服务 (`ai-service/`)**：
  ```powershell
  cd ai-service
  python -m venv .venv
  .\.venv\Scripts\Activate.ps1
  python -m pip install -e ".[dev]"
  ruff check .
  pytest
  uvicorn ai_service.main:app --reload
  # 健康检查：http://127.0.0.1:8000/internal/v1/health
  ```
- **Vue 前端 (`web/`)**：
  ```powershell
  cd web
  npm install
  npm run dev
  # 默认地址：http://127.0.0.1:5173
  ```

---

## 四、协作与分支纪律

1. **禁止直接在 `main` 大改**：按 `../CHECKLIST.md` 逐个垂直切片从 `main` 切出短分支（`feat/tX-...`）。
2. **TDD-lite + 离线可测**：先补边界单测再写实现；LLM 与 Embedding 在单测中必须使用确定性 Mock，不产生真实 API 费用。
3. **跨服务接口先改契约**：任何涉及 Java/Python/Vue 字段或错误码变更，先在总纲领窗口更新 `../SPEC.md` 并经确认后实施。
4. **严禁提交密钥**：所有密码与 DeepSeek / DashScope API Key 仅存放在未入库的本地 `.env` 中。
