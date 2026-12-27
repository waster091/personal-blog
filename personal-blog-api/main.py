import os
import hashlib
import logging
import secrets
import psycopg
from fastapi import Cookie, FastAPI, HTTPException, Response, Depends, Request, Query
from psycopg.rows import dict_row
from pwdlib import PasswordHash
from pydantic import BaseModel,Field
# Path 用来定位构建产物，FileResponse 用来把文件返回给浏览器。
from pathlib import Path
from fastapi.responses import FileResponse

# 生成安全的图片文件名，并从后端请求 Supabase Storage。
from uuid import UUID, uuid4
from urllib.error import HTTPError, URLError
from urllib.request import Request as StorageRequest, urlopen

from starlette.concurrency import run_in_threadpool
app = FastAPI()
logger = logging.getLogger("uvicorn.error")


# 创建 PostgreSQL 连接：优先使用部署环境的配置，本地开发有默认值。
def connect_db():
    # 设置了云数据库连接地址时，优先使用云数据库。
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
def list_posts(
    page: int | None = Query(default=None, ge=1, le=1_000_000),
    q: str = Query(default="", max_length=200),
    tag: str = Query(default="", max_length=200),
):
    with connect_db() as connection:
        # 保留旧版首页和其他调用者使用的数组响应。
        if page is None:
            return connection.execute(
                """
                SELECT id, title, body, published_at, tags
                FROM posts WHERE status = 'published' ORDER BY id
                """
            ).fetchall()

        # 统计数量和读取页面共用同一快照，避免并发发布时结果不一致。
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        # 只查询当前页的摘要，详情接口再返回完整正文。
        filters = """
            status = 'published'
            AND (%s = '' OR strpos(lower(title), lower(%s)) > 0
                         OR strpos(lower(body), lower(%s)) > 0)
            AND (%s = '' OR %s = ANY(tags))
        """
        keyword = q.strip()
        args = (keyword, keyword, keyword, tag, tag)
        total = connection.execute(
            f"SELECT count(*) AS total FROM posts WHERE {filters}", args
        ).fetchone()["total"]
        page_size = 9
        page = min(page, max(1, (total + page_size - 1) // page_size))
        items = connection.execute(
            rf"""
            SELECT id, title, published_at, tags,
                   left(btrim(regexp_replace(
                       translate(regexp_replace(regexp_replace(body,
                           '!?\[([^]]*)\]\([^)]+\)', '\1', 'g'),
                           '^\s*(#{{1,6}}|[-*>])\s+', '', 'gn'), chr(96) || '*~', ''),
                       '\s+', ' ', 'g')), 130) AS summary,
                   char_length(regexp_replace(body, '\s+', '', 'g')) AS character_count
            FROM posts WHERE {filters}
            ORDER BY id
            LIMIT %s OFFSET %s
            """,
            (*args, page_size, (page - 1) * page_size),
        ).fetchall()

    return {"items": items, "total": total, "page": page, "page_size": page_size}


@app.get("/api/posts/{post_id}")
def get_post(post_id: int):
    with connect_db() as connection:
        post = connection.execute(
            # 即使访客知道文章编号，公开详情接口也只返回已发布的文章。
            "SELECT id, title, body, published_at, tags FROM posts WHERE id = %s AND status = 'published'",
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
    tags: list[str] | None = None


class DraftBatchRequest(BaseModel):
    drafts: list[DraftRequest] = Field(min_length=1, max_length=50)


# 批量发布、下架和删除沿用相同的文章编号范围。
class BatchPostIdsRequest(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=100)


# 去重并校验编号，避免重复处理同一篇文章。
def get_batch_post_ids(batch: BatchPostIdsRequest) -> list[int]:
    post_ids = sorted(set(batch.ids))
    if any(post_id < 1 or post_id > 2_147_483_647 for post_id in post_ids):
        raise HTTPException(status_code=422, detail="文章编号无效")
    return post_ids


# 按编号顺序锁住整批文章，全部符合要求后才允许修改。
def lock_batch_posts(connection, post_ids: list[int], status: str, conflict_detail: str):
    locked = connection.execute(
        """
        SELECT id
        FROM posts
        WHERE id = ANY(%s) AND status = %s
        ORDER BY id
        FOR UPDATE
        """,
        (post_ids, status),
    ).fetchall()
    if len(locked) != len(post_ids):
        raise HTTPException(status_code=409, detail=conflict_detail)


# 新建单篇和批量新建共用标题校验与草稿写入。
def insert_draft(connection, draft: DraftRequest):
    title = draft.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="请输入文章标题")

    return connection.execute(
        """
        INSERT INTO posts (title, body, status, updated_at, tags)
        VALUES (%s, %s, 'draft', NOW(), %s)
        RETURNING id, title, status
        """,
        (title, draft.body, draft.tags or []),
    ).fetchone()


# 保存新草稿：先验证管理员会话，再写入文章表。
@app.post("/api/admin/posts", status_code=201)
def create_draft(draft: DraftRequest, _admin: dict = Depends(get_current_admin)):
    with connect_db() as connection:
        return insert_draft(connection, draft)


# 批量添加只创建草稿，任意一篇写入失败会回滚整批。
@app.post("/api/admin/posts/batch", status_code=201)
def create_drafts(batch: DraftBatchRequest, _admin: dict = Depends(get_current_admin)):
    with connect_db() as connection:
        return {"items": [insert_draft(connection, draft) for draft in batch.drafts]}


# 批量删除只匹配草稿，发现编号失效或文章已发布时回滚整批。
@app.post("/api/admin/posts/batch-delete")
def delete_drafts(batch: BatchPostIdsRequest, _admin: dict = Depends(get_current_admin)):
    post_ids = get_batch_post_ids(batch)

    with connect_db() as connection:
        lock_batch_posts(connection, post_ids, "draft", "部分草稿已删除或状态已变化，整批未删除")
        connection.execute("DELETE FROM posts WHERE id = ANY(%s)", (post_ids,))

    return {"ids": post_ids}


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
                COALESCE(r.tags, p.tags) AS tags,
                p.status,
                (r.post_id IS NOT NULL) AS has_revision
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
            "SELECT status, tags FROM posts WHERE id = %s FOR UPDATE",
            (post_id,),
        ).fetchone()

        if post is None:
            raise HTTPException(status_code=404, detail="没有找到这篇文章")

        # 旧版编辑器省略标签时，保留已有标签。
        tags = draft.tags
        if tags is None:
            tags = post["tags"]
            if post["status"] == "published":
                revision = connection.execute(
                    "SELECT tags FROM post_revisions WHERE post_id = %s",
                    (post_id,),
                ).fetchone()
                if revision is not None:
                    tags = revision["tags"]

        if post["status"] == "draft":
            # 尚未发布，可以直接保存到文章表。
            connection.execute(
                "UPDATE posts SET title = %s, body = %s, tags = %s, updated_at = NOW() WHERE id = %s",
                (title, draft.body, tags, post_id),
            )
        else:
            # 首次保存时新建修改稿，以后保存时更新同一份修改稿。
            connection.execute(
                """
                INSERT INTO post_revisions (post_id, title, body, tags)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (post_id) DO UPDATE
                SET title = EXCLUDED.title, body = EXCLUDED.body, tags = EXCLUDED.tags
                """,
                (post_id, title, draft.body, tags),
            )
            connection.execute(
                "UPDATE posts SET updated_at = NOW() WHERE id = %s",
                (post_id,),
            )

    # 数据库提交成功后，返回刚保存的编辑内容。
    return {
        "id": post_id,
        "title": title,
        "body": draft.body,
        "tags": tags,
        "status": post["status"],
        # 已发布文章保存成功后，数据库中就有一份修改稿。
        "has_revision": post["status"] == "published",
    }

# 后台文章列表：先检查管理员会话，再返回草稿和已发布文章的摘要。
@app.get("/api/admin/posts")
def list_admin_posts(_admin: dict = Depends(get_current_admin)):
    with connect_db() as connection:
        # 加上是否有待发布修改，让后台可以直接筛选，不必逐篇读取正文。
        return connection.execute(
            """
            SELECT p.id, p.title, p.status, p.updated_at,
                   EXISTS (
                       SELECT 1 FROM post_revisions AS r WHERE r.post_id = p.id
                   ) AS has_revision
            FROM posts AS p
            ORDER BY p.id DESC
            """
        ).fetchall()


# 单篇和批量发布共用同一条更新语句，保留已有的首次发布时间。
def publish_drafts_by_ids(connection, post_ids: list[int]):
    return connection.execute(
        """
        UPDATE posts
        SET status = 'published',
            published_at = COALESCE(published_at, NOW()),
            updated_at = NOW()
        WHERE id = ANY(%s) AND status = 'draft'
        RETURNING id, title, status
        """,
        (post_ids,),
    ).fetchall()


# 首次发布草稿：验证管理员会话，再发布数据库里已经保存的内容。
@app.post("/api/admin/posts/{post_id}/publish")
def publish_draft(
    post_id: int,
    _admin: dict = Depends(get_current_admin),
):
    with connect_db() as connection:
        published = publish_drafts_by_ids(connection, [post_id])

    if not published:
        raise HTTPException(status_code=404, detail="没有找到可发布的草稿")

    return published[0]


# 批量发布只处理草稿。有一篇已发布或不存在时，整批保持原样。
@app.post("/api/admin/posts/batch-publish")
def batch_publish_drafts(batch: BatchPostIdsRequest, _admin: dict = Depends(get_current_admin)):
    post_ids = get_batch_post_ids(batch)
    with connect_db() as connection:
        lock_batch_posts(connection, post_ids, "draft", "部分草稿已删除或状态已变化，整批未发布")
        publish_drafts_by_ids(connection, post_ids)

    return {"ids": post_ids}
# 后台删除草稿接口：验证管理员身份，根据文章编号删除未发布的草稿。
@app.delete("/api/admin/posts/{post_id}")
def delete_draft(
    post_id: int,
    _admin: dict = Depends(get_current_admin),
):
    # 在同一条 SQL 里检查文章状态并删除，确保只删除草稿。
    with connect_db() as connection:
        deleted_post = connection.execute(
            """
            DELETE FROM posts
            WHERE id = %s AND status = 'draft'
            RETURNING id
            """,
            (post_id,),
        ).fetchone()

        # 编号不存在，或者文章已经发布，都返回 404。
        if deleted_post is None:
            raise HTTPException(status_code=404, detail="没有找到可删除的草稿")

    # with 正常结束后，数据库会提交删除，再把被删除的编号返回给前端。
    return {"id": deleted_post["id"]}
# 单篇和批量下架共用同一流程，先转为草稿，再把已保存的修改带回去。
def unpublish_posts_by_ids(connection, post_ids: list[int]):
    unpublished = connection.execute(
        """
        UPDATE posts
        SET status = 'draft', updated_at = NOW()
        WHERE id = ANY(%s) AND status = 'published'
        RETURNING id, status
        """,
        (post_ids,),
    ).fetchall()

    if unpublished:
        # 只合并实际下架的文章的修改稿，其余文章继续保留原内容。
        connection.execute(
            """
            WITH revisions AS (
                DELETE FROM post_revisions
                WHERE post_id = ANY(%s)
                RETURNING post_id, title, body, tags
            )
            UPDATE posts AS p
            SET title = r.title, body = r.body, tags = r.tags
            FROM revisions AS r
            WHERE p.id = r.post_id
            """,
            ([post["id"] for post in unpublished],),
        )

    return unpublished


# 后台下架接口：检查管理员身份，把已发布文章转回草稿。
@app.post("/api/admin/posts/{post_id}/unpublish")
def unpublish_post(
    post_id: int,
    _admin: dict = Depends(get_current_admin),
):
    with connect_db() as connection:
        unpublished = unpublish_posts_by_ids(connection, [post_id])

    if not unpublished:
        raise HTTPException(status_code=404, detail="没有找到可下架的文章")

    return unpublished[0]


# 批量下架只处理已发布文章，有一篇状态发生变化时整批回滚。
@app.post("/api/admin/posts/batch-unpublish")
def batch_unpublish_posts(batch: BatchPostIdsRequest, _admin: dict = Depends(get_current_admin)):
    post_ids = get_batch_post_ids(batch)
    with connect_db() as connection:
        lock_batch_posts(connection, post_ids, "published", "部分文章已下架或状态已变化，整批未下架")
        unpublish_posts_by_ids(connection, post_ids)

    return {"ids": post_ids}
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
            "DELETE FROM post_revisions WHERE post_id = %s RETURNING title, body, tags",
            (post_id,),
        ).fetchone()

        if revision is None:
            raise HTTPException(status_code=409, detail="没有已保存的修改稿可发布")

        # 在同一个事务中更新公开内容，保留原来的文章编号。
        updated_post = connection.execute(
            """
            UPDATE posts
            SET title = %s,
            body = %s,
            tags = %s,
            updated_at = NOW()
            WHERE id = %s
            RETURNING id, title, body, status, tags
            """,
            (revision["title"], revision["body"], revision["tags"], post_id),
        ).fetchone()

    return updated_post
# 后台丢弃修改稿接口：验证管理员身份，删除修改稿并返回当前公开版。
@app.delete("/api/admin/posts/{post_id}/revision")
def discard_post_revision(
    post_id: int,
    _admin: dict = Depends(get_current_admin),
):
    with connect_db() as connection:
        # 先锁定已发布的文章，与保存、发布更新和下架使用同一行锁。
        post = connection.execute(
            """
            SELECT id, title, body, status, tags
            FROM posts
            WHERE id = %s AND status = 'published'
            FOR UPDATE
            """,
            (post_id,),
        ).fetchone()

        if post is None:
            raise HTTPException(status_code=404, detail="没有找到已发布的文章")

        # 删除这篇文章的修改稿。如果修改稿已被删除，继续返回公开版。
        deleted_revision = connection.execute(
            "DELETE FROM post_revisions WHERE post_id = %s",
            (post_id,),
        )
        if deleted_revision.rowcount:
            connection.execute(
                "UPDATE posts SET updated_at = NOW() WHERE id = %s",
                (post_id,),
            )

    # 数据库提交后，把公开版交给前端恢复编辑器内容。
    return post

# 图片上传限制：单张最多 5 MiB，第一版支持 PNG、JPEG 和 WebP。
MAX_IMAGE_SIZE = 5 * 1024 * 1024
IMAGE_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "webp": "image/webp",
}


# 用文件头识别格式，避免直接信任浏览器提供的文件类型。
def detect_image_extension(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"

    raise HTTPException(status_code=415, detail="请选择 PNG、JPEG 或 WebP 图片")


# FastAPI 使用服务器端密钥向 Supabase 上传或读取文件。
def request_storage(
    object_path: str,
    data: bytes | None = None,
    content_type: str | None = None,
) -> bytes:
    project_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    secret_key = os.getenv("SUPABASE_SECRET_KEY")

    if not project_url or not secret_key:
        raise HTTPException(status_code=503, detail="图片存储尚未配置")

    headers = {"apikey": secret_key}
    if content_type:
        headers["Content-Type"] = content_type

    request = StorageRequest(
        f"{project_url}/storage/v1/object/{object_path}",
        data=data,
        headers=headers,
    )

    try:
        with urlopen(request, timeout=15) as response:
            return response.read(MAX_IMAGE_SIZE + 1)
    except HTTPError as error:
        # 记录上游状态和操作，方便在 Render 中排查，避免记录请求头或密钥。
        logger.warning("Supabase Storage %s HTTP %s", request.get_method(), error.code)
        error.close()
        if data is None and error.code == 404:
            raise HTTPException(status_code=404, detail="图片不存在") from None
        raise HTTPException(status_code=502, detail="图片存储请求失败") from None
    except (URLError, OSError) as error:
        logger.warning("Supabase Storage %s connection error: %s",
                       request.get_method(), type(error).__name__)
        raise HTTPException(status_code=502, detail="暂时无法连接图片存储") from None


# 管理员上传图片，成功后返回可以写进 Markdown 的相对地址。
@app.post("/api/admin/images", status_code=201)
async def upload_image(request: Request, _admin: dict = Depends(get_current_admin)):
    image = bytearray()

    # 分段读取文件，超过大小限制时立即结束请求。
    async for chunk in request.stream():
        if len(image) + len(chunk) > MAX_IMAGE_SIZE:
            raise HTTPException(status_code=413, detail="图片不能超过 5 MiB")
        image.extend(chunk)

    data = bytes(image)
    extension = detect_image_extension(data)
    filename = f"{uuid4()}.{extension}"

    await run_in_threadpool(
        request_storage,
        f"blog-images/{filename}",
        data,
        IMAGE_TYPES[extension],
    )

    return {"url": f"/api/images/{filename}"}


# 读取私有图片，并按正确的图片类型返回给浏览器。
def read_image(image_id: UUID, extension: str) -> Response:
    content_type = IMAGE_TYPES.get(extension)
    if content_type is None:
        raise HTTPException(status_code=404, detail="图片不存在")

    data = request_storage(f"authenticated/blog-images/{image_id}.{extension}")
    if len(data) > MAX_IMAGE_SIZE:
        raise HTTPException(status_code=502, detail="存储中的图片超过大小限制")

    return Response(
        content=data,
        media_type=content_type,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


# 编辑器预览图片时，复用现有的管理员登录校验。
@app.get("/api/admin/images/{image_id}.{extension}")
def preview_image(
    image_id: UUID,
    extension: str,
    _admin: dict = Depends(get_current_admin),
):
    return read_image(image_id, extension)


# 访客读取图片前，检查有没有已发布文章引用这个地址。
@app.get("/api/images/{image_id}.{extension}")
def public_image(image_id: UUID, extension: str):
    reference = f"](/api/images/{image_id}.{extension})"

    with connect_db() as connection:
        post = connection.execute(
            """
            SELECT 1 FROM posts
            WHERE status = 'published' AND strpos(body, %s) > 0
            LIMIT 1
            """,
            (reference,),
        ).fetchone()

    if post is None:
        raise HTTPException(status_code=404, detail="图片不存在")

    return read_image(image_id, extension)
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