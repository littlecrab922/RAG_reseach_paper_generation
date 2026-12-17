-- PostgreSQL 16 + pgvector 双 Schema 与双账号权限隔离初始化脚本
-- 说明：
-- 1. 首次启动空数据卷时由 Postgres 容器自动执行。
-- 2. 上线/开通云主机前，请将下方占位密码替换为强密码，并与本地/云端 .env 保持一致
--    （若容器已初始化，可用 postgres 管理员执行 ALTER ROLE ... WITH PASSWORD '...' 修改）。

-- 1. 启用 pgvector 扩展（安装于 public schema，供 vector 类型及操作符使用）
CREATE EXTENSION IF NOT EXISTS vector;

-- 2. 创建隔离角色：Java 业务账号 & Python AI 专用受限账号
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rag_java') THEN
        CREATE ROLE rag_java LOGIN PASSWORD 'CHANGE_ME_JAVA_DB_PASSWORD';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rag_ai') THEN
        CREATE ROLE rag_ai LOGIN PASSWORD 'CHANGE_ME_AI_DB_PASSWORD';
    END IF;
END
$$;

-- 3. 创建隔离 Schema
CREATE SCHEMA IF NOT EXISTS biz AUTHORIZATION rag_java;
CREATE SCHEMA IF NOT EXISTS ai AUTHORIZATION rag_ai;

-- 4. 严格收紧权限边界：
--    - 禁止在 public schema 随意建表（保留 USAGE 以便访问 pgvector 类型与操作符）
--    - 物理隔离 biz 与 ai：rag_ai 对 biz 零权限；rag_java 对 ai 零写权限
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO rag_java, rag_ai;

REVOKE ALL ON SCHEMA biz FROM PUBLIC, rag_ai;
GRANT ALL PRIVILEGES ON SCHEMA biz TO rag_java;

REVOKE ALL ON SCHEMA ai FROM PUBLIC, rag_java;
GRANT ALL PRIVILEGES ON SCHEMA ai TO rag_ai;

ALTER ROLE rag_java SET search_path TO biz, public;
ALTER ROLE rag_ai SET search_path TO ai, public;

-- 5. 初始化 Python 专属向量切片表（ai.document_chunks，1024 维对齐 DashScope text-embedding-v3）
CREATE TABLE IF NOT EXISTS ai.document_chunks (
    id              BIGSERIAL PRIMARY KEY,
    document_id     BIGINT NOT NULL,
    page_no         INT NOT NULL,
    chunk_index     INT NOT NULL,
    content         TEXT NOT NULL,
    char_count      INT NOT NULL,
    bbox_json       JSONB NULL,
    embedding       vector(1024) NOT NULL,
    embedding_model VARCHAR(128) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uk_ai_chunks_doc_idx UNIQUE (document_id, chunk_index)
);

ALTER TABLE ai.document_chunks OWNER TO rag_ai;

CREATE INDEX IF NOT EXISTS idx_ai_chunks_document_id
    ON ai.document_chunks (document_id);

CREATE INDEX IF NOT EXISTS idx_ai_chunks_embedding_hnsw
    ON ai.document_chunks USING hnsw (embedding vector_cosine_ops);
