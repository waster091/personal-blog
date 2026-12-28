# 博客扩展接口：公开资料、文章导航、阅读统计、标签管理和图库。
from typing import Annotated
from uuid import UUID

from editor import log_event
from fastapi import APIRouter, Cookie, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints


# 站内配图只能选择上传接口生成的相对路径。
ImageURL = Annotated[str, StringConstraints(
    pattern=r"^(?:/api/images/[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\.(?:png|webp|jpg))?$"
)]


class ImageRecord(BaseModel):
    url: ImageURL = Field(min_length=1)
    name: str = Field(min_length=1, max_length=255)
    hidden: bool = False
    thumb_url: ImageURL = ""
    display_url: ImageURL = ""


class Profile(BaseModel):
    nickname: str = Field(max_length=50)
    bio: str = Field(max_length=2000)
    avatar: ImageURL
    github: str = Field(pattern=r"^(?:https://github\.com/[a-zA-Z0-9-]+/?)?$", max_length=150)


class Settings(BaseModel):
    signature: str = Field(max_length=200)
    background: ImageURL
    show_banner: bool
    show_profile: bool
    show_tags: bool


class Site(Profile, Settings):
    pass


class TagChange(BaseModel):
    source: str = Field(min_length=1, max_length=200)
    target: str = Field(default="", max_length=200)


class ImageVisibility(BaseModel):
    url: ImageURL
    hidden: bool


class Reader(BaseModel):
    reader: UUID


# 公开文章按发布时间倒序排列，旧文章的空时间排在最后。
PUBLIC_POSTS = """
    SELECT id, title, tags, published_at FROM posts
    WHERE status = 'published' AND NOT private AND deleted_at IS NULL
"""
LATEST = " ORDER BY published_at DESC NULLS LAST, id DESC"


def create_blog_router(connect_db, get_current_admin):
    router = APIRouter(prefix="/api")
    admin = APIRouter(prefix="/admin", dependencies=[Depends(get_current_admin)])

    # 个人资料和站点设置分开更新，避免两个页面相互覆盖。
    @router.get("/site")
    def site():
        with connect_db() as db:
            row = db.execute("SELECT * FROM blog_site").fetchone()
            result = Site.model_validate(row).model_dump()
            if not result["show_banner"]:
                result["background"] = ""
            result["articles"] = db.execute(
                "SELECT count(*) AS total FROM (" + PUBLIC_POSTS + ") p"
            ).fetchone()["total"]
            result["categories"] = db.execute("""
                SELECT c.id,c.name FROM categories c WHERE EXISTS (
                    SELECT 1 FROM posts p WHERE p.category_id=c.id AND p.status='published'
                    AND NOT p.private AND p.deleted_at IS NULL
                ) ORDER BY c.name
            """).fetchall()
            result["tags"] = db.execute("""
                SELECT tag, count(*) AS total FROM posts CROSS JOIN LATERAL unnest(tags) AS tag
                WHERE status = 'published' AND NOT private AND deleted_at IS NULL
                GROUP BY tag ORDER BY total DESC, tag
            """).fetchall()
            return result

    @admin.get("/site", response_model=Site)
    def get_settings():
        with connect_db() as db:
            return db.execute("SELECT * FROM blog_site").fetchone()

    @admin.put("/profile", response_model=Profile)
    def save_profile(profile: Profile, actor=Depends(get_current_admin)):
        with connect_db() as db:
            log_event(db, actor["username"], "保存公开资料")
            return db.execute("""
                UPDATE blog_site SET nickname = %(nickname)s, bio = %(bio)s,
                    avatar = %(avatar)s, github = %(github)s RETURNING *
            """, profile.model_dump()).fetchone()

    @admin.put("/settings", response_model=Settings)
    def save_settings(settings: Settings, actor=Depends(get_current_admin)):
        with connect_db() as db:
            log_event(db, actor["username"], "修改网站设置")
            return db.execute("""
                UPDATE blog_site SET signature = %(signature)s, background = %(background)s,
                    show_banner = %(show_banner)s, show_profile = %(show_profile)s,
                    show_tags = %(show_tags)s RETURNING *
            """, settings.model_dump()).fetchone()

    @router.get("/archive")
    def archive():
        with connect_db() as db:
            return db.execute(PUBLIC_POSTS + LATEST).fetchall()

    # 只在公开文章中选择前后篇和共同标签最多的三篇。
    @router.get("/posts/{post_id}/links")
    def post_links(post_id: int):
        with connect_db() as db:
            row = db.execute("""
                WITH visible AS (
                    SELECT id, title, tags, published_at,
                           lag(id) OVER w AS newer, lead(id) OVER w AS older
                    FROM posts WHERE status = 'published' AND NOT private AND deleted_at IS NULL
                    WINDOW w AS (ORDER BY published_at DESC NULLS LAST, id DESC)
                )
                SELECT
                    (SELECT json_build_object('id', id, 'title', title)
                     FROM visible WHERE id = p.older) AS previous,
                    (SELECT json_build_object('id', id, 'title', title)
                     FROM visible WHERE id = p.newer) AS next,
                    (SELECT json_agg(json_build_object('id', id, 'title', title))
                     FROM (
                        SELECT id, title FROM visible v
                        WHERE v.id <> p.id AND v.tags && p.tags
                        ORDER BY (SELECT count(DISTINCT t) FROM unnest(v.tags) t
                                  WHERE t = ANY(p.tags)) DESC, published_at DESC NULLS LAST, id DESC
                        LIMIT 3
                     ) related) AS related
                FROM visible p WHERE p.id = %s
            """, (post_id,)).fetchone()
            if not row:
                raise HTTPException(404, "没有找到这篇文章")
            return row

    # 登录 Cookie 限定在 /api/admin 下。此处允许访客上报，已登录作者跳过计数。
    @router.post("/admin/reads/{post_id}")
    def record_read(post_id: int, visitor: Reader, admin_session: str | None = Cookie(None)):
        if admin_session:
            try:
                get_current_admin(admin_session)
                return {"counted": False}
            except HTTPException as error:
                if error.status_code != 401:
                    raise
        with connect_db() as db:
            # 只有去重记录首次写入时才增加汇总，同一事务保证同时成功。
            added = db.execute("""
                WITH first_read AS (
                    INSERT INTO blog_readers(day, post_id, reader)
                    SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date, id, %s
                    FROM posts WHERE id = %s AND status = 'published' AND NOT private AND deleted_at IS NULL
                    ON CONFLICT DO NOTHING RETURNING day, post_id
                )
                INSERT INTO blog_reads(day, post_id, views)
                SELECT day, post_id, 1 FROM first_read
                ON CONFLICT (post_id, day) DO UPDATE SET views = blog_reads.views + 1
                RETURNING day
            """, (visitor.reader, post_id)).fetchone()
            if added:
                db.execute("DELETE FROM blog_readers WHERE day < %s - 1", (added["day"],))
            return {"counted": bool(added)}

    @admin.get("/dashboard")
    def dashboard(days: int = 7):
        if days not in (7, 30, 90):
            raise HTTPException(422, "仅支持 7、30 或 90 天")
        with connect_db() as db:
            result = db.execute("""
                SELECT count(*) AS articles, count(*) FILTER (WHERE status='draft') AS drafts,
                       count(*) FILTER (WHERE private) AS private_count,
                       (SELECT count(*) FROM post_schedule) AS scheduled,
                       (SELECT COALESCE(sum(views),0)::bigint FROM blog_reads) AS views
                FROM posts WHERE deleted_at IS NULL
            """).fetchone()
            result["latest"] = db.execute(PUBLIC_POSTS + LATEST + " LIMIT 5").fetchall()
            result["trend"] = db.execute("""
                WITH days AS (
                    SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date - n AS day
                    FROM generate_series(0, %s::int - 1) AS n
                )
                SELECT day, COALESCE(sum(views), 0)::bigint AS views
                FROM days LEFT JOIN blog_reads USING(day) GROUP BY day ORDER BY day
            """, (days,)).fetchall()
            result["popular"] = db.execute("""
                SELECT p.id,p.title,sum(r.views)::bigint AS views FROM blog_reads r
                JOIN posts p ON p.id=r.post_id WHERE p.status='published' AND NOT p.private
                AND p.deleted_at IS NULL AND r.day > (now() AT TIME ZONE 'Asia/Shanghai')::date - %s::int
                GROUP BY p.id ORDER BY views DESC,p.id DESC LIMIT 10
            """, (days,)).fetchall()
            result["categories"] = db.execute("""
                SELECT coalesce(c.name,'未分类') AS name,count(*) AS total FROM posts p
                LEFT JOIN categories c ON c.id=p.category_id WHERE p.deleted_at IS NULL
                GROUP BY c.id,c.name ORDER BY total DESC
            """).fetchall()
            result["storage"] = db.execute("""
                SELECT count(*) AS total,count(*)-count(bytes) AS unknown,
                       coalesce(sum(bytes+derivative_bytes),0)::bigint AS bytes FROM blog_images
            """).fetchone()
            result["ai"] = db.execute("""
                SELECT count(*) AS calls,count(*) FILTER (WHERE success) AS successes,
                       sum(input_tokens) AS inputs,sum(output_tokens) AS outputs,
                       count(*) FILTER (WHERE input_tokens IS NULL OR output_tokens IS NULL) AS unknown
                FROM ai_calls WHERE created_at >=
                    ((now() AT TIME ZONE 'Asia/Shanghai')::date - (%s::int-1))::timestamp AT TIME ZONE 'Asia/Shanghai'
            """, (days,)).fetchone()
            return result

    # 标签计数以文章为单位，同一篇的公开版和修改稿只计一次。
    @admin.get("/tags")
    def tags():
        with connect_db() as db:
            return db.execute("""
                SELECT tag, count(DISTINCT p.id) AS total
                FROM posts p LEFT JOIN post_revisions r ON p.id = r.post_id
                CROSS JOIN LATERAL unnest(p.tags || r.tags) AS tag
                GROUP BY tag ORDER BY total DESC, tag
            """).fetchall()

    @admin.put("/tags")
    def change_tag(change: TagChange, actor=Depends(get_current_admin)):
        target = change.target.strip()
        if target == change.source or any(c in target for c in ",，\r\n"):
            raise HTTPException(422, "请填写不同的单个标签")
        with connect_db() as db:
            log_event(db, actor["username"], "修改标签")
            # 按编号锁住受影响文章，版本号随标签一起更新，防止旧编辑器回写。
            rows = db.execute("""
                SELECT p.id, p.tags, r.tags AS revision FROM posts p
                LEFT JOIN post_revisions r ON r.post_id = p.id
                WHERE %s = ANY(p.tags) OR %s = ANY(r.tags)
                ORDER BY p.id FOR UPDATE OF p
            """, (change.source, change.source)).fetchall()
            if not rows:
                raise HTTPException(409, "标签已改变，请刷新")
            def replace(tags: list[str]) -> list[str]:
                names = [target if name == change.source else name for name in tags]
                return list(dict.fromkeys(name for name in names if name))

            for row in rows:
                db.execute("""
                    UPDATE posts SET tags=%s, edit_version=edit_version+1, updated_at=now()
                    WHERE id=%s
                """, (replace(row["tags"]), row["id"]))
                if row["revision"] is not None:
                    db.execute("UPDATE post_revisions SET tags=%s WHERE post_id=%s",
                               (replace(row["revision"]), row["id"]))
            return {"updated": len(rows)}

    # 引用范围包括回收站、待发布修改和个人资料，方便复用旧图。
    @admin.get("/images")
    def images():
        with connect_db() as db:
            return db.execute("""
                SELECT i.url,i.name,i.hidden,i.bytes,i.thumb_url,i.display_url, ARRAY(
                    SELECT concat('#', id, ' ', title, CASE WHEN deleted_at IS NOT NULL
                        THEN '（回收站）' WHEN private THEN '（私密）' WHEN status='draft' THEN '（草稿）' ELSE '（公开）' END)
                    FROM posts WHERE cover=i.url OR strpos(body, i.url)>0
                    UNION ALL
                    SELECT concat('#', post_id, ' ', title, '（修改稿）')
                    FROM post_revisions WHERE cover=i.url OR strpos(body, i.url)>0
                    UNION ALL SELECT concat('#',post_id,'（预约）') FROM post_schedule
                    WHERE snapshot->>'cover'=i.url OR strpos(snapshot->>'body',i.url)>0
                    UNION ALL SELECT DISTINCT concat('#',post_id,'（历史版本）') FROM post_history
                    WHERE snapshot->>'cover'=i.url OR strpos(snapshot->>'body',i.url)>0
                    UNION ALL SELECT '头像' FROM blog_site WHERE avatar=i.url
                    UNION ALL SELECT '背景' FROM blog_site WHERE background=i.url
                ) AS refs
                FROM blog_images i ORDER BY uploaded_at DESC, url
            """).fetchall()

    @admin.put("/images")
    def set_visibility(image: ImageVisibility, actor=Depends(get_current_admin)):
        with connect_db() as db:
            log_event(db, actor["username"], "修改图库可见性")
            row = db.execute("UPDATE blog_images SET hidden=%s WHERE url=%s RETURNING hidden",
                             (image.hidden, image.url)).fetchone()
            if not row:
                raise HTTPException(404, "没有找到图片")
            return row

    router.include_router(admin)
    return router
