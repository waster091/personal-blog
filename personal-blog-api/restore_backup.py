# ZIP 恢复工具：在隔离的本地 PostgreSQL 恢复文章和修改稿，配图写入本地目录。
import argparse
import json
import os
import re
from datetime import datetime
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import psycopg
from fastapi import HTTPException
from psycopg.types.json import Jsonb
from psycopg.conninfo import conninfo_to_dict
from pydantic import BaseModel, Field

from blog_features import ImageURL, ImageRecord, Site
from main import DraftRequest, BLOG_IMAGE_FILENAME, BLOG_IMAGE_LINK, MAX_IMAGE_SIZE, detect_image_extension


METADATA_PATH = re.compile(r"post-([1-9]\d*)/metadata\.json")
BACKUP_IMAGE_LINK = re.compile(rf"(!\[[^\]\n]*\]\()\.\./images/({BLOG_IMAGE_FILENAME})(?=\))")


class PostMetadata(BaseModel):
    id: int = Field(ge=1, le=2_147_483_647)
    title: str
    status: str
    tags: list[str]
    published_at: datetime | None
    updated_at: datetime | None
    deleted_at: datetime | None
    revision_title: str | None
    revision_tags: list[str] | None
    summary: str = ""
    cover: ImageURL = ""
    private: bool = False
    pinned: bool = False
    category_id: int | None = None
    revision_category_id: int | None = None
    edit_version: int = Field(default=1,ge=1)
    revision_summary: str | None = None
    revision_cover: ImageURL | None = None


def validate_local_database(database_url: str) -> None:
    # 使用显式指定的本机测试库，避免读取当前服务的线上配置。
    settings = conninfo_to_dict(database_url)
    loopback = {"localhost", "127.0.0.1", "::1"}
    if settings.get("host") not in loopback or settings.get("hostaddr", settings["host"]) not in loopback:
        raise ValueError("请指定本机 PostgreSQL 地址")
    if not settings.get("dbname") or "service" in settings:
        raise ValueError("请在连接串中直接指定本地测试数据库名")


def read_post_body(archive: ZipFile, filename: str, title: str, images: set[str]) -> str:
    content = archive.read(filename).decode("utf-8")
    heading = f"# {title}\n\n"
    if not content.startswith(heading):
        raise ValueError(f"{filename} 与备份中的标题不一致")
    body = BACKUP_IMAGE_LINK.sub(r"\1/api/images/\2", content[len(heading):])
    images.update(match[2] for match in BLOG_IMAGE_LINK.finditer(body))
    return body


def restore_backup(archive_path: Path, database_url: str, images_dir: Path) -> tuple[int, int]:
    validate_local_database(database_url)
    with ZipFile(archive_path) as archive:
        # 只读取固定名称的条目，不会把压缩包里的任意路径展开到磁盘。
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("备份中存在重复文件名")
        manifest = json.loads(archive.read("backup.json"))
        if manifest["missing_images"]:
            raise ValueError("备份记录了缺失配图，请先补齐原图后重新导出")

        images: set[str] = set()
        # 旧版 ZIP 没有图库或资料，仍从正文收集图片。
        site = Site.model_validate(manifest["site"]) if "site" in manifest else None
        gallery = [ImageRecord.model_validate(item) for item in manifest.get("images", [])]
        derivatives = set()
        for item in gallery:
            images.add(item.url.split("/")[-1])
            derivatives.update(url.split("/")[-1] for url in (item.display_url,item.thumb_url) if url)
        images.update(derivatives)
        # 历史及预约可能引用已从当前文章移除的配图。
        for record in manifest.get("history", []) + manifest.get("schedule", []):
            data = DraftRequest.model_validate(record["snapshot"])
            if data.cover:
                images.add(data.cover.split("/")[-1])
            images.update(m[2] for m in BLOG_IMAGE_LINK.finditer(data.body))
        if site:
            images.update(url.split("/")[-1] for url in (site.avatar, site.background) if url)
        posts = []
        for name in names:
            match = METADATA_PATH.fullmatch(name)
            if not match:
                continue
            post = PostMetadata.model_validate_json(archive.read(name))
            folder = f"post-{post.id}"
            if post.id != int(match[1]) or post.status not in {"draft", "published"}:
                raise ValueError(f"{name} 的文章编号或状态无效")
            body = read_post_body(archive, f"{folder}/article.md", post.title, images)
            revision = None
            if post.revision_title is not None:
                if post.status != "published" or post.revision_tags is None:
                    raise ValueError(f"{name} 的修改稿状态无效")
                revision = read_post_body(archive, f"{folder}/revision.md", post.revision_title, images)
            images.update(url.split("/")[-1] for url in (post.cover, post.revision_cover) if url)
            posts.append((post, body, revision))
        if manifest["post_count"] != len(posts):
            raise ValueError("备份清单和实际文章数不一致")

        # 锁住空文章表，防止演练恢复时另一个连接新增文章。
        with psycopg.connect(database_url) as connection:
            connection.execute("LOCK TABLE posts IN SHARE ROW EXCLUSIVE MODE")
            if connection.execute("SELECT 1 FROM posts LIMIT 1").fetchone():
                raise ValueError("目标数据库已经有文章，请另建一个空测试库")

            # 先恢复配图再提交文章。重试时可以复用同名同内容的文件。
            images_dir.mkdir(parents=True, exist_ok=True)
            for name in sorted(images):
                with archive.open(f"images/{name}") as image:
                    data = image.read(MAX_IMAGE_SIZE + 1)
                try:
                    correct_type = detect_image_extension(data) == name.rsplit(".", 1)[1]
                except HTTPException:
                    correct_type = False
                if not correct_type or len(data) > MAX_IMAGE_SIZE:
                    raise ValueError(f"备份中的配图无效：{name}")
                target = images_dir / name
                try:
                    with target.open("xb") as output:
                        output.write(data)
                except FileExistsError:
                    with target.open("rb") as existing:
                        if existing.read(MAX_IMAGE_SIZE + 1) != data:
                            raise ValueError(f"图片目录已有不同内容的同名文件：{name}") from None

            # 先还原原始名称与隐藏标记，再补齐旧备份中只有链接的图片。
            if site:
                connection.execute("""
                    UPDATE blog_site SET nickname=%(nickname)s, avatar=%(avatar)s, bio=%(bio)s,
                        github=%(github)s, background=%(background)s, signature=%(signature)s,
                        show_banner=%(show_banner)s, show_profile=%(show_profile)s, show_tags=%(show_tags)s
                """, site.model_dump())
            for category in manifest.get("categories", []):
                connection.execute("INSERT INTO categories(id,name) OVERRIDING SYSTEM VALUE VALUES (%s,%s)",
                                   (category["id"],category["name"]))
            if manifest.get("categories"):
                connection.execute("SELECT setval(pg_get_serial_sequence('categories','id'),max(id)) FROM categories")
            for item in gallery:
                size = (images_dir/item.url.split("/")[-1]).stat().st_size
                extra = sum((images_dir/url.split("/")[-1]).stat().st_size
                            for url in (item.display_url,item.thumb_url) if url)
                connection.execute("""
                    INSERT INTO blog_images(url,name,hidden,bytes,display_url,thumb_url,derivative_bytes)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)
                """,(item.url,item.name,item.hidden,size,item.display_url,item.thumb_url,extra))
            for filename in images - derivatives:
                connection.execute("INSERT INTO blog_images(url,name,bytes) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                                   (f"/api/images/{filename}", filename, (images_dir / filename).stat().st_size))

            for post, body, revision in posts:
                connection.execute(
                    """
                    INSERT INTO posts (id, title, body, status, tags, published_at, updated_at, deleted_at, summary, cover,
                                       private,pinned,category_id,edit_version)
                    OVERRIDING SYSTEM VALUE VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (post.id, post.title, body, post.status, post.tags, post.published_at, post.updated_at,
                     post.deleted_at, post.summary, post.cover, post.private,post.pinned,post.category_id,post.edit_version),
                )
                if revision is not None:
                    connection.execute(
                        "INSERT INTO post_revisions (post_id, title, body, tags, summary, cover, category_id) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                        (post.id, post.revision_title, revision, post.revision_tags,
                         post.revision_summary or "", post.revision_cover or "",post.revision_category_id),
                    )

            for item in manifest.get("history", []):
                connection.execute("""
                    INSERT INTO post_history(post_id,created_at,kind,snapshot) VALUES (%s,%s,%s,%s)
                """, (item["post_id"],item["created_at"],item["kind"],Jsonb(item["snapshot"])))
            # 旧版备份没有历史记录，恢复完成时为当前可编辑版本补一条起始记录。
            connection.execute("""
                INSERT INTO post_history(post_id,kind,snapshot)
                SELECT p.id,'恢复备份',jsonb_build_object(
                    'title',coalesce(r.title,p.title),'body',coalesce(r.body,p.body),
                    'tags',coalesce(r.tags,p.tags),'cover',coalesce(r.cover,p.cover),
                    'summary',coalesce(r.summary,p.summary),
                    'category_id',CASE WHEN r.post_id IS NULL THEN p.category_id ELSE r.category_id END)
                FROM posts p LEFT JOIN post_revisions r ON r.post_id=p.id
                WHERE NOT EXISTS (SELECT 1 FROM post_history h WHERE h.post_id=p.id)
            """)
            for item in manifest.get("schedule", []):
                connection.execute("""
                    INSERT INTO post_schedule(post_id,due_at,source_version,snapshot) VALUES (%s,%s,%s,%s)
                """, (item["post_id"],item["due_at"],item["source_version"],Jsonb(item["snapshot"])))
            for item in manifest.get("reads", []):
                connection.execute("INSERT INTO blog_reads(post_id,day,views) VALUES (%s,%s,%s)",
                                   (item["post_id"], item["day"], item["views"]))

            # 后续新建文章时从当前最大编号之后继续分配。
            if posts:
                connection.execute(
                    "SELECT setval(pg_get_serial_sequence('posts', 'id'), %s)",
                    (max(post.id for post, _, _ in posts),),
                )
    return len(posts), len(images)


def main() -> None:
    parser = argparse.ArgumentParser(description="将博客 ZIP 恢复到已初始化的本地空库")
    parser.add_argument("archive", type=Path, help="博客导出的 ZIP 文件")
    parser.add_argument("--images-dir", required=True, type=Path, help="本地配图目录")
    arguments = parser.parse_args()
    database_url = os.getenv("BLOG_RESTORE_DATABASE_URL")
    if not database_url:
        parser.exit(2, "请先设置 BLOG_RESTORE_DATABASE_URL，指向本地空测试库。\n")
    try:
        posts, images = restore_backup(arguments.archive, database_url, arguments.images_dir)
    except (psycopg.Error, BadZipFile, KeyError, TypeError, OSError, ValueError) as error:
        # 数据库异常只报告类别，避免在终端输出连接信息。
        detail = type(error).__name__ if isinstance(error, psycopg.Error) else str(error)
        parser.exit(1, f"恢复失败：{detail}\n")
    print(f"已恢复 {posts} 篇文章和 {images} 张配图。")


if __name__ == "__main__":
    main()
