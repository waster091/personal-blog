# 博客部署配置：构建 Vue 前端，再打包并运行 FastAPI 后端。

# 第一阶段使用 Node.js 检查并构建前端，生成 dist 目录。
FROM node:24-bookworm-slim AS frontend
WORKDIR /build
COPY personal-blog-web/package.json personal-blog-web/package-lock.json ./
RUN npm ci
COPY personal-blog-web/ ./
RUN npm run type-check && npm run build-only

# 第二阶段使用 Python 3.11 安装后端依赖，放入后端代码和前端构建产物。
FROM python:3.11-slim-bookworm
WORKDIR /app
COPY personal-blog-api/requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY personal-blog-api/main.py personal-blog-api/blog_features.py personal-blog-api/editor.py personal-blog-api/operations.py ./
COPY --from=frontend /build/dist ./dist

# 容器启动时运行 Uvicorn，监听 Render 分配的端口。
CMD ["sh", "-c", "exec python -m uvicorn main:app --host 0.0.0.0 --port ${PORT:-10000}"]