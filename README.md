# 个人博客

本文记录博客的访问地址、部署步骤和上线后的验证流程。

## 线上地址

[个人博客首页](https://personal-blog-6e38.onrender.com/)

## 部署顺序

1. 推送代码前，在 Supabase 的 **SQL Editor** 打开 **New query**，粘贴并运行 `personal-blog-api/schema.sql`。本次新增分类、预约、历史版本、图片元数据、操作日志、AI 用量和备份记录。脚本支持重复运行，已有文章会保留。
2. 在 Render 服务的 **Environment** 中确认已有的 `DATABASE_URL`、`SUPABASE_URL`、`SUPABASE_SECRET_KEY` 和线上 Cookie 配置。要使用 AI 写作助手，按下方说明设置 DeepSeek 环境变量。
3. 将代码提交并推送到 GitHub 的 `master` 分支。Render 会读取 `Dockerfile`，构建 Vue 并启动 FastAPI。等 **Events** 里本次部署显示 **Live** 再验证。
4. 如果本地后端使用另一套 PostgreSQL 数据库，本地验证前也要在那套数据库运行同一份 SQL。

## 预约发布与每周备份

1. 执行完整的 `personal-blog-api/schema.sql`。在 Supabase Storage 创建 **私有** 存储桶 `blog-backups`，关闭 Public，允许存放 4 MiB 的二进制分片。原有 `blog-images` 也应为私有桶，站内文章和图片经过 FastAPI 检查访问权限。
2. 在 GitHub 仓库 **Settings → Secrets and variables → Actions** 添加三个仓库密钥 `DATABASE_URL`、`SUPABASE_URL`、`SUPABASE_SECRET_KEY`。对应值与 Render 后端相同。数据库连接串需能从 GitHub 运行器访问。所有密钥只填入平台的密钥配置。
3. 提交时包含 `.github/workflows/weekly-backup.yml`、`editor.py`、`operations.py` 及 `weekly_backup.py`。工作流进入默认分支后，在 GitHub **Actions → Weekly blog backup → Run workflow** 手动运行一次。在博客的「数据备份」页检查结果并下载 ZIP。工作流计划为每周六 19:00 UTC，即北京时间周日 03:00。任务实际启动时间受平台调度影响。
4. 后台「立即备份」和「重新备份」会从当前数据生成新副本。完整 ZIP 按分片存放，下载时由后台组装并校验。只有新副本校验成功后才清理旧副本，保留最近三份成功记录对应的文件。
5. 定时发布使用数据库时间。服务每次连接都会检查到期预约。若希望 Render 休眠时数据库也能主动发布，在 Supabase 启用 Cron（pg_cron），再在 SQL Editor 用表所有者运行以下语句。它每分钟执行一次，到期任务可由数据库和应用同时检查，实际发布由行锁保护。

```sql
-- 在 Supabase 的 public 架构中检查到期预约。
SELECT cron.schedule(
    'personal-blog-publish',
    '* * * * *',
    'SELECT public.publish_due_posts()'
);
```

写作页停笔 3 秒后自动保存，标题为空时保留浏览器副本。连续自动保存合并为一条历史，手动保存、发布和恢复各自留档，每篇最多保留 30 条。在「文章管理」里选择「定时发布」，后续可在「管理预约」里仅改时间或同时替换内容。转为私密会立即取消预约。旧图大小可在「图片管理」里点「补录旧图大小」。

## AI 写作助手配置

在 Render 的 **personal-blog → Environment** 添加以下变量，保存后部署包含 DeepSeek 接入的代码。

| 环境变量 | 值 |
| --- | --- |
| `DEEPSEEK_API_KEY` | 在 DeepSeek 开放平台创建的 API 密钥 |
| `DEEPSEEK_MODEL` | `deepseek-flash` |

密钥只放在后端环境变量中。管理员点击「生成写作建议」时，FastAPI 会将当前正文发给 DeepSeek，并验证返回的标题、摘要和标签。

## 部署验证清单

- [ ] 新开标签页访问首页，检查已发布文章、搜索、标签筛选、分页和图片显示。
- [ ] 登录后台，检查标题搜索，以及「全部文章 / 草稿 / 已发布 / 有待发布修改」筛选。
- [ ] 新建草稿，上传图片并确认实时预览。首次保存后继续在原页编辑，再次保存后确认后台只有一篇同编号的草稿，然后从原页发布。
- [ ] 编辑已发布文章并保存修改稿，用访客窗口确认公开版仍是旧内容。发布更新后确认正文和图片已更新。
- [ ] 测试批量添加、发布、下架和删除。确认勾选计数按状态显示，发布的文章能从首页访问，下架后文章回到草稿。
- [ ] 分别删除一篇草稿和批量删除多篇草稿，确认正常列表无对应条目，回收站可以按原编号恢复。
- [ ] 在新建页和已有草稿编辑页分别输入内容后刷新，检查恢复和丢弃按钮。首次保存过的新建页刷新后应仍打开原草稿，「写文章」入口应打开一个新的空表单。
- [ ] 下载单篇导出和全站备份。检查 ZIP 能解压，包含 `article.md`、有修改稿时的 `revision.md` 和图片。查看 `backup.json` 内的 `missing_images` 是否为空。
- [ ] 在一篇文章中写几级标题和重复标题。确认目录链接分别跳到正确的位置，带章节链接直接打开也能定位。
- [ ] 在后台点击 AI 写作助手，分别采纳标题、摘要和标签。摘要会填入独立的摘要栏，标签会合并到已有输入。确认应用建议后仍可以手动编辑和保存。
- [ ] 首次部署本功能后保留一个已载入新版的标签页。下一次部署成功后，切回旧标签页或等待约一分钟，应出现「网站已更新」。保存正在写的内容后，点击刷新并确认提示消失。

## 本轮测试与恢复演练

### 推送前更新数据库

在正在运行博客的 Supabase 项目里重新执行 `personal-blog-api/schema.sql`。`edit_version` 和 `create_request_id` 分别用于发现旧版本保存和识别重复的首次保存请求。脚本可以重复执行，完成后再推送代码。本地连接不同的数据库时，也需要更新其结构。

### 在隔离的本地 PostgreSQL 跑自动测试

在 pgAdmin 新建本地数据库，例如 `blog_verify`。测试会在该库里建立随机命名的 schema（放测试表的独立空间），结束后删除它们。连接串格式为 `postgresql://用户:密码@127.0.0.1:5432/blog_verify`。密码包含特殊字符时，使用 URL 编码。

```powershell
cd D:\personal-blog\personal-blog-api
.\.venv\Scripts\python.exe -m pip install httpx
$env:BLOG_TEST_DATABASE_URL = Read-Host '请输入本地测试库连接串' -MaskInput
.\.venv\Scripts\python.exe -B -m unittest -v test_blog
```

当前有 11 项测试，新增私密权限、预约快照、历史恢复和备份失败保留检查。测试覆盖访客不能读取草稿、回收站恢复、批量删除冲突、两页保存冲突、重复新建、修改稿发布、ZIP 往返验证和 DeepSeek 错误提示。DeepSeek 使用模拟响应，无需 API 密钥。

### 把实际 ZIP 恢复到本地

1. 在管理后台下载单篇文章或全站备份。另建一个本地空库，例如 `blog_restore`，连到该库并执行 `personal-blog-api/schema.sql`。
2. 在后端终端执行下面的命令，把示例的下载路径改为你的 ZIP。恢复会保留文章编号、公开状态、回收站状态、标签和修改稿。站内图片恢复到指定文件夹，外链仍使用原地址。
3. 启动后端后，打开 `http://127.0.0.1:8001/api/posts`，再用其中一篇的文章编号打开 `http://127.0.0.1:8001/post/文章编号`（若本地后端打包了前端）。如果使用单独的 Vue 开发服务器，让 Vite 代理到同一个后端端口。
4. 要在恢复库登录后台，先在同一终端设置好 `DATABASE_URL`，再用 `create_admin.py` 创建本地管理员。全站 ZIP 还会恢复分类、历史版本、预约、图片副本和站点设置。管理员账号和登录会话需在目标库单独设置。图片目录只配在此次本地演练的终端。

```powershell
cd D:\personal-blog\personal-blog-api
$env:BLOG_RESTORE_DATABASE_URL = Read-Host '请输入本地空恢复库连接串' -MaskInput
$env:BLOG_LOCAL_IMAGES_DIR = Join-Path $env:TEMP 'personal-blog-restore-images'
.\.venv\Scripts\python.exe restore_backup.py 'C:\路径\blog-backup.zip' --images-dir $env:BLOG_LOCAL_IMAGES_DIR
# 恢复成功后，在同一个 PowerShell 窗口用该数据库和图片目录启动后端。
$env:DATABASE_URL = $env:BLOG_RESTORE_DATABASE_URL
.\.venv\Scripts\python.exe -m uvicorn main:app --port 8001
```

目标库已有文章时脚本会停止。备份清单里有缺图时，先补齐原图再导出。恢复中断后，同一备份可以复用已经写入的同内容图片；数据库写入会在失败时回滚。

### 在新版页面手动复查

- 打开同一篇测试草稿的两个标签页，再在 A 保存修改。用 B 修改并保存，确认 B 保留自己的输入，也能查看 A 保存的正文。核对后再把需要的内容合并入编辑器并保存。
- 在管理后台顶部确认能找到「下载全站备份」。在新建和编辑页确认标题下方有「AI 写作助手」。输入几句测试文字并生成建议。
- 首次保存网络重试可直接用自动测试验证。手动测试时，如果首次保存收到网络错误，保持同一表单继续点「保存草稿」，然后到文章管理确认同一请求只生成一篇。

## 实际遇到的问题

本地测试时，FastAPI 连接 Neon 曾出现 ConnectionTimeout。
根据后端日志定位到数据库连接步骤，后来切换到 Supabase，
复用原有的建表脚本，并重新验证文章查询和后台读写。
