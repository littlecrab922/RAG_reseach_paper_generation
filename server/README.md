# RAG Java Server

Java 业务后端的 V0.1 骨架，负责业务 API 入口、统一响应和后续的文档、文件及 AI 服务编排。

## 环境要求

- JDK 21
- Maven 3.9+

## 本地启动

```powershell
.\mvnw.cmd spring-boot:run
```

也可以使用已安装的 Maven：

```powershell
mvn spring-boot:run
```

启动后可访问：

- Java 健康接口：`http://127.0.0.1:8080/api/v1/health`
- Spring Actuator：`http://127.0.0.1:8080/actuator/health`

健康接口返回统一结构：

```json
{
  "success": true,
  "data": {
    "status": "ok",
    "service": "RAG Java Server",
    "version": "0.1.0",
    "environment": "local"
  }
}
```

## 测试和打包

```powershell
.\mvnw.cmd test
.\mvnw.cmd package
java -jar target/rag-server.jar
```

可通过环境变量覆盖默认配置：

```powershell
$env:SERVER_PORT = "8081"
$env:APP_ENVIRONMENT = "development"
mvn spring-boot:run
```

当前版本只提供后端骨架和健康接口，尚未连接 PostgreSQL、MinIO 或 Python AI 服务。
