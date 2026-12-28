# 文章管理扩展：统一快照、分类、置顶、私密、预约和历史版本。
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field


class Category(BaseModel):
    name: str = Field(min_length=1, max_length=50)


class Pin(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=100)
    pinned: bool


class Visibility(BaseModel):
    private: bool
    expected_version: int


class Schedule(BaseModel):
    due_at: datetime
    expected_version: int
    replace_content: bool = True


def log_event(db, actor, action, detail=""):
    db.execute("INSERT INTO blog_events(actor,action,detail) VALUES (%s,%s,%s)",
               (actor, action, str(detail)))


# 调用方持有文章行锁，避免读取到拼接的新旧版本。
def snapshot(db, post_id):
    return db.execute("""
        SELECT coalesce(r.title,p.title) AS title, coalesce(r.body,p.body) AS body,
               coalesce(r.tags,p.tags) AS tags, coalesce(r.summary,p.summary) AS summary,
               coalesce(r.cover,p.cover) AS cover,
               CASE WHEN r.post_id IS NULL THEN p.category_id ELSE r.category_id END AS category_id
        FROM posts p LEFT JOIN post_revisions r ON p.id=r.post_id WHERE p.id=%s
    """, (post_id,)).fetchone()


def history(db, post_id, kind, content=None):
    # 只合并最后五分钟内相邻的自动保存，手动节点单独保留。
    if kind == "自动保存":
        db.execute("""
            DELETE FROM post_history WHERE id=(
                SELECT id FROM post_history WHERE post_id=%s ORDER BY id DESC LIMIT 1
            ) AND kind='自动保存' AND created_at > now()-interval '5 minutes'
        """, (post_id,))
    db.execute("INSERT INTO post_history(post_id,kind,snapshot) VALUES(%s,%s,%s)",
               (post_id, kind, Jsonb(content if content is not None else snapshot(db, post_id))))
    db.execute("""
        DELETE FROM post_history WHERE id IN (
            SELECT id FROM post_history WHERE post_id=%s ORDER BY id DESC OFFSET 30
        )
    """, (post_id,))


def cancel_jobs(db, ids):
    return db.execute("DELETE FROM post_schedule WHERE post_id=ANY(%s)", (ids,)).rowcount


def locked_post(db, post_id, version):
    row = db.execute("""
        SELECT id,private,status,edit_version FROM posts
        WHERE id=%s AND deleted_at IS NULL FOR UPDATE
    """, (post_id,)).fetchone()
    if not row:
        raise HTTPException(404, "文章不存在")
    if row["edit_version"] != version:
        raise HTTPException(409, {"code": "edit_conflict", "message": "请核对最新版本"})
    return row


def create_editor_router(connect_db, get_admin):
    router = APIRouter(prefix="/api/admin")

    # 只读私密已发布版。配图通过原有管理员预览接口加载。
    @router.get("/read/{post_id}")
    def read_private(post_id: int, admin=Depends(get_admin)):
        with connect_db() as db:
            post = db.execute("""
                SELECT id,title,body,tags,cover,published_at,
                       (SELECT coalesce(sum(views),0) FROM blog_reads WHERE post_id=posts.id) AS views
                FROM posts WHERE id=%s AND private AND status='published' AND deleted_at IS NULL
            """, (post_id,)).fetchone()
            if not post:
                raise HTTPException(404, "私密文章不存在")
            return post

    @router.get("/categories")
    def categories(admin=Depends(get_admin)):
        with connect_db() as db:
            return db.execute("SELECT id,name FROM categories ORDER BY name").fetchall()

    @router.post("/categories")
    @router.put("/categories/{category_id}")
    def save_category(data: Category, category_id: int | None = None, admin=Depends(get_admin)):
        name = data.name.strip()
        if not name:
            raise HTTPException(422, "请输入分类名称")
        with connect_db() as db:
            db.execute("LOCK TABLE categories IN SHARE ROW EXCLUSIVE MODE")
            if db.execute("SELECT 1 FROM categories WHERE name=%s AND id IS DISTINCT FROM %s",
                          (name, category_id)).fetchone():
                raise HTTPException(409, "分类名称已存在")
            if category_id is None:
                row = db.execute("INSERT INTO categories(name) VALUES (%s) RETURNING *", (name,)).fetchone()
            else:
                row = db.execute("UPDATE categories SET name=%s WHERE id=%s RETURNING *",
                                 (name, category_id)).fetchone()
            if not row:
                raise HTTPException(404, "分类不存在")
            log_event(db, admin["username"], "保存分类", row["id"])
            return row

    @router.delete("/categories/{category_id}")
    def delete_category(category_id: int, admin=Depends(get_admin)):
        with connect_db() as db:
            # 清除预约中的旧编号，历史快照保留原文，恢复时检查分类是否仍存在。
            db.execute("""
                UPDATE posts SET edit_version=edit_version+1
                WHERE category_id=%s OR id IN (SELECT post_id FROM post_revisions WHERE category_id=%s)
            """, (category_id, category_id))
            db.execute("""
                UPDATE post_schedule SET snapshot=jsonb_set(snapshot,'{category_id}','null')
                WHERE snapshot->>'category_id'=%s
            """, (str(category_id),))
            db.execute("DELETE FROM categories WHERE id=%s", (category_id,))
            log_event(db, admin["username"], "删除分类", category_id)
            return {"ok": True}

    @router.post("/pin")
    def pin(data: Pin, admin=Depends(get_admin)):
        ids = sorted(set(data.ids))
        with connect_db() as db:
            updated = db.execute("""
                UPDATE posts SET pinned=%s WHERE id=ANY(%s) AND status='published'
                AND NOT private AND deleted_at IS NULL
            """, (data.pinned, ids))
            if updated.rowcount != len(ids):
                raise HTTPException(409, "只能置顶公开文章，请刷新后重试")
            log_event(db, admin["username"], "置顶" if data.pinned else "取消置顶", ids)
            return {"ids": ids}

    @router.put("/posts/{post_id}/visibility")
    def visibility(post_id: int, data: Visibility, admin=Depends(get_admin)):
        with connect_db() as db:
            row = locked_post(db, post_id, data.expected_version)
            if row["private"] != data.private:
                cancel_jobs(db, [post_id])
                db.execute("""
                    UPDATE posts SET private=%s, pinned=false, edit_version=edit_version+1
                    WHERE id=%s
                """, (data.private, post_id))
                log_event(db, admin["username"], "转为私密" if data.private else "解除私密", post_id)
            return {"ok": True}

    @router.get("/posts/{post_id}/history")
    def versions(post_id: int, admin=Depends(get_admin)):
        with connect_db() as db:
            return db.execute("""
                SELECT id, created_at, kind, snapshot FROM post_history
                WHERE post_id=%s ORDER BY id DESC LIMIT 30
            """, (post_id,)).fetchall()

    @router.get("/posts/{post_id}/schedule")
    def get_schedule(post_id: int, admin=Depends(get_admin)):
        with connect_db() as db:
            return db.execute("SELECT due_at,snapshot FROM post_schedule WHERE post_id=%s",
                              (post_id,)).fetchone()

    @router.put("/posts/{post_id}/schedule")
    def schedule(post_id: int, data: Schedule, admin=Depends(get_admin)):
        with connect_db() as db:
            row = locked_post(db, post_id, data.expected_version)
            if row["private"]:
                raise HTTPException(409, "请先解除私密")
            if not data.due_at.tzinfo or not db.execute(
                "SELECT %s::timestamptz > now() AS valid", (data.due_at,)
            ).fetchone()["valid"]:
                raise HTTPException(422, "请选择未来的北京时间")
            if data.replace_content:
                db.execute("""
                    INSERT INTO post_schedule(post_id,due_at,snapshot,source_version)
                    VALUES (%s,%s,%s,%s) ON CONFLICT(post_id) DO UPDATE SET
                    due_at=excluded.due_at,snapshot=excluded.snapshot,source_version=excluded.source_version
                """, (post_id, data.due_at, Jsonb(snapshot(db,post_id)), data.expected_version))
            elif not db.execute("UPDATE post_schedule SET due_at=%s WHERE post_id=%s",
                                (data.due_at, post_id)).rowcount:
                raise HTTPException(409, "预约已失效")
            log_event(db, admin["username"], "设置预约", post_id)
            return {"due_at": data.due_at}

    @router.delete("/posts/{post_id}/schedule")
    def cancel(post_id: int, expected_version: int, admin=Depends(get_admin)):
        with connect_db() as db:
            locked_post(db, post_id, expected_version)
            cancel_jobs(db,[post_id])
            log_event(db, admin["username"], "取消预约", post_id)
            return {"ok": True}

    return router
