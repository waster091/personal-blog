import os
import hashlib
import secrets
import psycopg
from fastapi import Cookie, FastAPI, HTTPException, Response,Depends
from psycopg.rows import dict_row
from pwdlib import PasswordHash
from pydantic import BaseModel,Field
# Path 用来定位构建产物，FileResponse 用来把文件返回给浏览器。
from pathlib import Path
from fastapi.responses import FileResponse
app = FastAPI()


# 创建 PostgreSQL 连接：优先使用部署环境的配置，本地开发有默认值。
def connect_db():
    # 设置了云数据库连接地址时，优先连接 Neon。
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        return psycopg.connect(
            database_url,
            row_factory=dict_row,
            connect_timeout=10,
        )
    return psycopg.connect(
        host=os.getenv("BLOG_DB_HOST", "127.0.0.1"),
        port=int(os.getenv("BLOG_DB_PORT", "5432")),
        dbname=os.getenv("BLOG_DB_NAME", "personal_blog"),
        user=os.getenv("BLOG_DB_USER", "postgres"),
        # 密码由启动终端或部署平台提供。
        password=os.environ["BLOG_DB_PASSWORD"],
        row_factory=dict_row,
        connect_timeout=5,
    )


@app.get("/api/posts")
def list_posts():
    with connect_db() as connection:
        return connection.execute(
            # 公开首页只列出已发布的文章。
            "SELECT id, title, body FROM posts WHERE status = 'published' ORDER BY id"
        ).fetchall()


@app.get("/api/posts/{post_id}")
def get_post(post_id: int):
    with connect_db() as connection:
        post = connection.execute(
            # 即使访客知道文章编号，公开详情接口也只返回已发布的文章。
            "SELECT id, title, body FROM posts WHERE id = %s AND status = 'published'",
            (post_id,),
        ).fetchone()

    if post is None:
        raise HTTPException(status_code=404, detail="没有找到这篇文章")

    return post

class AdminLoginRequest(BaseModel):
    username: str
    password: str


password_hasher = PasswordHash.recommended()

# 用户名不存在时也执行一次哈希校验，减少两种失败情况的耗时差异。
dummy_password_hash = password_hasher.hash("unused-placeholder")


@app.post("/api/admin/login")
def login_admin(credentials: AdminLoginRequest, response: Response):
    # 通过参数占位符 %s 单独传入用户名。
    with connect_db() as connection:
        admin = connection.execute(
            "SELECT id, username, password_hash FROM admins WHERE username = %s",
            (credentials.username.strip(),),
        ).fetchone()

    stored_hash = admin["password_hash"] if admin else dummy_password_hash
    password_is_valid = password_hasher.verify(credentials.password, stored_hash)

    # 用户名不存在和密码错误都返回同一条提示。
    if admin is None or not password_is_valid:
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    
    # 浏览器保存随机令牌，数据库保存令牌的哈希。
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()

    with connect_db() as connection:
        connection.execute(
            """
            INSERT INTO admin_sessions (token_hash, admin_id, expires_at)
            VALUES (%s, %s, NOW() + INTERVAL '8 hours')
            """,
            (token_hash, admin["id"]),
        )

    response.set_cookie(
        key="admin_session",
        value=token,
        max_age=8 * 60 * 60,
        httponly=True,
        samesite="lax",
        # 线上启用 Secure，浏览器只通过 HTTPS 发送登录 Cookie。
        secure=os.getenv("BLOG_COOKIE_SECURE", "false").lower() == "true",  # 当前用本机 HTTP 调试，正式上线使用 HTTPS 并改成 True。
        path="/api/admin",
    )
    return {"verified": True, "username": admin["username"]}
@app.get("/api/admin/me")
def get_current_admin(admin_session: str | None = Cookie(default=None)):
    if not admin_session:
        raise HTTPException(status_code=401, detail="请先登录")

    # 用 Cookie 里的令牌计算哈希，只查尚未过期的会话。
    token_hash = hashlib.sha256(admin_session.encode()).hexdigest()

    with connect_db() as connection:
        admin = connection.execute(
            """
            SELECT admins.id, admins.username
            FROM admin_sessions
            JOIN admins ON admins.id = admin_sessions.admin_id
            WHERE admin_sessions.token_hash = %s
              AND admin_sessions.expires_at > NOW()
            """,
            (token_hash,),
        ).fetchone()

    if admin is None:
        raise HTTPException(status_code=401, detail="会话无效或已过期")

    return admin
# 管理员退出登录：删除当前会话，再通知浏览器清除登录 Cookie。
@app.post("/api/admin/logout")
def logout_admin(
    response: Response,
    admin_session: str | None = Cookie(default=None),
):
    if admin_session:
        # 数据库保存的是令牌哈希，用它定位并删除当前会话。
        token_hash = hashlib.sha256(admin_session.encode()).hexdigest()
        with connect_db() as connection:
            connection.execute(
                "DELETE FROM admin_sessions WHERE token_hash = %s",
                (token_hash,),
            )

    # 清除 Cookie 时，路径要和登录时设置的路径一致。
    response.delete_cookie(key="admin_session", path="/api/admin")
    return {"logged_out": True}


# 定义保存草稿需要的字段。标题必填，正文可以先留空。
class DraftRequest(BaseModel):
    title: str = Field(max_length=200)
    body: str = ""


# 保存新草稿：先验证管理员会话，再写入文章表。
@app.post("/api/admin/posts", status_code=201)
def create_draft(draft: DraftRequest, _admin: dict = Depends(get_current_admin)):
    # 去掉标题两端的空白，避免把一串空格存成标题。
    title = draft.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="请输入文章标题")

    # 由后端指定 draft 状态，保存成功后返回新文章的编号。
    with connect_db() as connection:
        post = connection.execute(
            """
            INSERT INTO posts (title, body, status)
            VALUES (%s, %s, 'draft')
            RETURNING id, title, status
            """,
            (title, draft.body),
        ).fetchone()

    return post

# 读取后台编辑内容：优先返回修改稿，没有修改稿时返回文章当前内容。
@app.get("/api/admin/posts/{post_id}")
def get_editable_post(post_id: int, _admin: dict = Depends(get_current_admin)):
    with connect_db() as connection:
        # 保留没有修改稿的文章，让普通草稿和已发布文章都能打开。
        post = connection.execute(
            """
            SELECT
                p.id,
                COALESCE(r.title, p.title) AS title,
                COALESCE(r.body, p.body) AS body,
                p.status
            FROM posts AS p
            LEFT JOIN post_revisions AS r ON r.post_id = p.id
            WHERE p.id = %s
            """,
            (post_id,),
        ).fetchone()

    if post is None:
        raise HTTPException(status_code=404, detail="没有找到这篇文章")

    return post
# 保存后台编辑内容：未发布文章直接更新，已发布文章保存独立修改稿。
@app.put("/api/admin/posts/{post_id}")
def save_post_edits(
    post_id: int,
    draft: DraftRequest,
    _admin: dict = Depends(get_current_admin),
):
    # 去掉标题首尾空格，拒绝空标题。
    title = draft.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="请输入文章标题")

    with connect_db() as connection:
        # 读取文章状态并锁定这一行，避免保存途中被另一个请求发布。
        post = connection.execute(
            "SELECT status FROM posts WHERE id = %s FOR UPDATE",
            (post_id,),
        ).fetchone()

        if post is None:
            raise HTTPException(status_code=404, detail="没有找到这篇文章")

        if post["status"] == "draft":
            # 尚未发布，可以直接保存到文章表。
            connection.execute(
                "UPDATE posts SET title = %s, body = %s WHERE id = %s",
                (title, draft.body, post_id),
            )
        else:
            # 首次保存时新建修改稿，以后保存时更新同一份修改稿。
            connection.execute(
                """
                INSERT INTO post_revisions (post_id, title, body)
                VALUES (%s, %s, %s)
                ON CONFLICT (post_id) DO UPDATE
                SET title = EXCLUDED.title, body = EXCLUDED.body
                """,
                (post_id, title, draft.body),
            )

    # 数据库提交成功后，返回刚保存的编辑内容。
    return {
        "id": post_id,
        "title": title,
        "body": draft.body,
        "status": post["status"],
    }

# 后台文章列表：先检查管理员会话，再返回草稿和已发布文章的摘要。
@app.get("/api/admin/posts")
def list_admin_posts(_admin: dict = Depends(get_current_admin)):
    with connect_db() as connection:
        # 列表只需要编号、标题和状态，正文由详情接口单独读取。
        return connection.execute(
            """
            SELECT id, title, status
            FROM posts
            ORDER BY id DESC
            """
        ).fetchall()


# 首次发布草稿：验证管理员会话，再发布数据库里已经保存的内容。
@app.post("/api/admin/posts/{post_id}/publish")
def publish_draft(
    post_id: int,
    _admin: dict = Depends(get_current_admin),
):
    with connect_db() as connection:
        # 只发布仍处于草稿状态的文章，并返回更新后的状态。
        published_post = connection.execute(
            """
            UPDATE posts
            SET status = 'published'
            WHERE id = %s AND status = 'draft'
            RETURNING id, title, status
            """,
            (post_id,),
        ).fetchone()

    # 编号不存在或文章已经发布时，不会更新任何一行。
    if published_post is None:
        raise HTTPException(status_code=404, detail="没有找到可发布的草稿")

    return published_post

# 发布文章更新：验证管理员会话，把已保存的修改稿应用到公开文章。
@app.post("/api/admin/posts/{post_id}/publish-update")
def publish_post_update(
    post_id: int,
    _admin: dict = Depends(get_current_admin),
):
    with connect_db() as connection:
        # 和保存接口一样先锁定文章，防止发布过程中另一请求改写修改稿。
        post = connection.execute(
            "SELECT id FROM posts WHERE id = %s AND status = 'published' FOR UPDATE",
            (post_id,),
        ).fetchone()

        if post is None:
            raise HTTPException(status_code=404, detail="没有找到已发布的文章")

        # 取出待发布的标题和正文，并删除这份修改稿。
        revision = connection.execute(
            "DELETE FROM post_revisions WHERE post_id = %s RETURNING title, body",
            (post_id,),
        ).fetchone()

        if revision is None:
            raise HTTPException(status_code=409, detail="没有已保存的修改稿可发布")

        # 在同一个事务中更新公开内容，保留原来的文章编号。
        updated_post = connection.execute(
            """
            UPDATE posts
            SET title = %s, body = %s
            WHERE id = %s
            RETURNING id, title, body, status
            """,
            (revision["title"], revision["body"], post_id),
        ).fetchone()

    return updated_post

# 定位 Docker 镜像里与 main.py 同级的前端构建目录。
WEB_DIST = Path(__file__).resolve().parent / "dist"


# 优先返回真实文件，其余网页地址交给 Vue Router 处理。
@app.get("/{path:path}", include_in_schema=False)
def serve_frontend(path: str):
    # 未匹配的 API 请求仍然返回 404。
    if path == "api" or path.startswith("api/"):
        raise HTTPException(status_code=404, detail="接口不存在")

    # 只允许读取 dist 内的文件。
    requested_file = (WEB_DIST / path).resolve()
    if not requested_file.is_relative_to(WEB_DIST):
        raise HTTPException(status_code=404, detail="文件不存在")

    if requested_file.is_file():
        return FileResponse(requested_file)

    # 缺失的脚本、样式和图片应返回 404。
    if path.startswith("assets/") or requested_file.suffix:
        raise HTTPException(status_code=404, detail="文件不存在")

    # 首页和直接打开的文章链接都先加载 Vue 的入口。
    index_file = WEB_DIST / "index.html"
    if not index_file.is_file():
        raise HTTPException(status_code=404, detail="前端尚未构建")

    return FileResponse(index_file)