# 个人博客

本文记录博客的访问地址、部署流程和实际遇到的问题。

## 线上地址
- 博客首页：[https://personal-blog-6e38.onrender.com/]

## 部署流程
1. 把部署配置提交并推送到 GitHub。
2. Render 从 master 分支读取 Dockerfile，打包 Vue 并启动 FastAPI。
3. FastAPI 通过 Render 的 DATABASE_URL 连接 Supabase PostgreSQL。
4. 部署后验证公开文章接口、管理员登录、草稿保存和发布更新。

## 实际遇到的问题
本地测试时，FastAPI 连接 Neon 曾出现 ConnectionTimeout。
根据后端日志定位到数据库连接步骤，后来切换到 Supabase，
复用原有的建表脚本，并重新验证文章查询和后台读写。