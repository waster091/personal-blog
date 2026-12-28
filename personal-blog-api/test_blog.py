# 博客回归测试：用独立 PostgreSQL schema 验证公开权限、编辑冲突、幂等保存和备份恢复。
import base64
import io
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from main import app, password_hasher
from restore_backup import restore_backup, validate_local_database


TEST_DATABASE_URL = os.getenv("BLOG_TEST_DATABASE_URL")
SCHEMA_SQL = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO"
    "+X2ioAAAAASUVORK5CYII="
)
PASSWORD = "local-regression-test"


@contextmanager
def temporary_schema(database_url):
    # 使用随机 schema，只清理由本次测试创建的表。
    name = f"blog_test_{uuid4().hex}"
    identifier = sql.Identifier(name)
    with psycopg.connect(database_url) as connection:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(identifier))
    isolated_url = make_conninfo(database_url, options=f"-c search_path={name}")
    try:
        with psycopg.connect(isolated_url, autocommit=True) as connection:
            connection.execute(SCHEMA_SQL)
            connection.execute(SCHEMA_SQL)
            connection.execute(
                "INSERT INTO admins (username, password_hash) VALUES (%s, %s)",
                ("tester", password_hasher.hash(PASSWORD)),
            )
        yield isolated_url
    finally:
        with psycopg.connect(database_url) as connection:
            connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(identifier))


@unittest.skipUnless(TEST_DATABASE_URL, "Set BLOG_TEST_DATABASE_URL for PostgreSQL regression tests")
class BlogRegressionTests(unittest.TestCase):
    def setUp(self):
        validate_local_database(TEST_DATABASE_URL)
        self.database = self.enterContext(temporary_schema(TEST_DATABASE_URL))
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {
            "DATABASE_URL": self.database,
            "BLOG_LOCAL_IMAGES_DIR": str(self.directory / "source-images"),
            "BLOG_COOKIE_SECURE": "false",
        }))
        self.admin = self.enterContext(TestClient(app))
        self.visitor = self.enterContext(TestClient(app))
        self.assertEqual(
            self.admin.post("/api/admin/login", json={"username": "tester", "password": PASSWORD}).status_code,
            200,
        )

    def create_post(self, body="原正文", headers=None):
        response = self.admin.post("/api/admin/posts", json={"title": "测试文章", "body": body}, headers=headers)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def save(self, post, body):
        return self.admin.put(f"/api/admin/posts/{post['id']}", json={
            "title": post["title"], "body": body, "expected_version": post["edit_version"],
        })

    def test_draft_is_private_and_trash_restores_same_id(self):
        post = self.create_post()
        admin_path = f"/api/admin/posts/{post['id']}"
        public_path = f"/api/posts/{post['id']}"
        self.assertEqual(self.visitor.get(public_path).status_code, 404)
        self.assertEqual(self.visitor.get(admin_path).status_code, 401)
        self.assertEqual(self.admin.delete(admin_path).status_code, 200)
        self.assertEqual(self.admin.get(admin_path).status_code, 404)
        self.assertEqual(self.admin.post(f"/api/admin/trash/{post['id']}/restore").status_code, 200)
        self.assertEqual(self.admin.get(admin_path).json()["id"], post["id"])
        self.assertEqual(self.save(post, "删除前打开的旧版本").status_code, 409)
        self.assertEqual(self.visitor.get(public_path).status_code, 404)

    def test_unpublished_revision_and_stale_publish(self):
        post = self.create_post()
        post_id, version = post["id"], post["edit_version"]
        admin_path = f"/api/admin/posts/{post_id}"
        public_path = f"/api/posts/{post_id}"
        self.assertEqual(self.admin.post(f"{admin_path}/publish?expected_version={version}").status_code, 200)
        editing = self.admin.get(admin_path).json()
        first = self.save(editing, "待发布的正文").json()
        second = self.save(first, "更新后的待发布正文").json()
        self.assertEqual(self.visitor.get(public_path).json()["body"], "原正文")
        self.assertEqual(self.admin.post(
            f"{admin_path}/publish-update?expected_version={first['edit_version']}"
        ).status_code, 409)
        self.assertEqual(self.admin.delete(
            f"{admin_path}/revision?expected_version={first['edit_version']}"
        ).status_code, 409)
        self.assertEqual(self.admin.post(
            f"{admin_path}/publish-update?expected_version={second['edit_version']}"
        ).status_code, 200)
        self.assertEqual(self.visitor.get(public_path).json()["body"], "更新后的待发布正文")

    def test_batch_delete_checks_all_selected_posts(self):
        first, second = self.create_post(), self.create_post()
        self.admin.post(f"/api/admin/posts/{second['id']}/publish")
        payload = {"ids": [first["id"], second["id"]]}
        self.assertEqual(self.admin.post("/api/admin/posts/batch-delete", json=payload).status_code, 409)
        self.assertEqual(self.admin.get(f"/api/admin/posts/{first['id']}").status_code, 200)
        self.assertEqual(self.admin.get("/api/admin/trash").json(), [])

    def test_other_tab_cannot_overwrite_latest_draft(self):
        post = self.create_post()
        result = self.save(post, "标签页 A")
        self.assertEqual(result.status_code, 200)
        conflict = self.save(post, "标签页 B")
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["detail"]["code"], "edit_conflict")
        self.assertEqual(self.admin.get(f"/api/admin/posts/{post['id']}").json()["body"], "标签页 A")
        self.assertEqual(self.save(result.json(), "核对后的合并正文").status_code, 200)

    def test_concurrent_first_save_creates_only_one_draft(self):
        headers = {"Idempotency-Key": str(uuid4())}
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.create_post, "请求一", headers)
            second = pool.submit(self.create_post, "请求二", headers)
            saved = first.result()
            replay = second.result()
        self.assertEqual(saved, replay)
        self.assertEqual(len(self.admin.get("/api/admin/posts").json()), 1)

    def test_zip_round_trip_restores_private_and_public_images(self):
        public_img = self.admin.post("/api/admin/images", content=PNG).json()["url"]
        draft_img = self.admin.post("/api/admin/images", content=PNG).json()["url"]
        post = self.create_post(f"![公开图]({public_img})")
        admin_path = f"/api/admin/posts/{post['id']}"
        self.assertEqual(self.admin.post(f"{admin_path}/publish").status_code, 200)
        editable = self.admin.get(admin_path).json()
        self.assertEqual(self.save(editable, f"![待发布图]({draft_img})").status_code, 200)
        backup = self.admin.get("/api/admin/backup")
        self.assertEqual(backup.status_code, 200, backup.text[:100] if backup.status_code != 200 else "")
        self.assertEqual(self.visitor.get("/api/admin/backup").status_code, 401)
        archive_path = self.directory / "backup.zip"
        archive_path.write_bytes(backup.content)

        with temporary_schema(TEST_DATABASE_URL) as target:
            restored_images = self.directory / "restored-images"
            self.assertEqual(restore_backup(archive_path, target, restored_images), (1, 2))
            with self.assertRaisesRegex(ValueError, "已经有文章"):
                restore_backup(archive_path, target, restored_images)
            with patch.dict(os.environ, {"DATABASE_URL": target, "BLOG_LOCAL_IMAGES_DIR": str(restored_images)}):
                self.assertEqual(self.visitor.get(f"/api/posts/{post['id']}").json()["body"], f"![公开图]({public_img})")
                self.assertEqual(self.visitor.get(public_img).content, PNG)
                self.assertEqual(self.visitor.get(draft_img).status_code, 404)
                self.assertEqual(self.admin.post(
                    "/api/admin/login", json={"username": "tester", "password": PASSWORD},
                ).status_code, 200)
                self.assertEqual(self.admin.get(admin_path).json()["body"], f"![待发布图]({draft_img})")
                self.assertEqual(self.admin.get(draft_img.replace("/api/images/", "/api/admin/images/")).content, PNG)
                self.assertGreater(self.create_post()["id"], post["id"])

    # 公开转私密后，旧链接、搜索、阅读记录、预约和原图须一起失效。
    def test_private_article_and_image_access(self):
        url = self.admin.post("/api/admin/images", content=PNG).json()["url"]
        post = self.create_post(f"![专属图片]({url})")
        path = f"/api/admin/posts/{post['id']}"
        current = self.admin.post(path + "/publish").json()
        self.assertEqual(self.visitor.get(url).status_code, 200)
        version = current["edit_version"]
        self.assertEqual(self.admin.put(path + "/schedule", json={
            "expected_version": version, "due_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        }).status_code, 200)
        self.assertEqual(self.admin.put(path + "/visibility", json={
            "expected_version": version, "private": True,
        }).status_code, 200)
        self.assertIsNone(self.admin.get(path + "/schedule").json())
        self.assertEqual(self.admin.get(f"/api/admin/read/{post['id']}").status_code, 200)
        self.assertEqual(self.visitor.get(f"/api/admin/read/{post['id']}").status_code, 401)
        for target in (url, url + "?original=true", f"/api/posts/{post['id']}", f"/api/posts/{post['id']}/links"):
            self.assertEqual(self.visitor.get(target).status_code, 404)
        self.assertEqual(self.visitor.get("/api/archive").json(), [])
        self.assertEqual(self.visitor.get("/api/posts?page=1&q=测试").json()["total"], 0)
        counted = self.visitor.post(f"/api/admin/reads/{post['id']}", json={"reader": str(uuid4())})
        self.assertFalse(counted.json()["counted"])

    # 直接在隔离测试库调前到期时间，验证休眠后首次读取就能发布正确的版本。
    def test_schedule_preserves_later_edits(self):
        post = self.create_post("已确认")
        path = f"/api/admin/posts/{post['id']}"
        due = datetime.now(timezone.utc) + timedelta(days=1)
        self.assertEqual(self.admin.put(path + "/schedule", json={
            "expected_version": post["edit_version"], "due_at": due.isoformat(),
        }).status_code, 200)
        edited = self.save(post, "后来写的内容").json()
        self.assertEqual(self.admin.put(path + "/schedule", json={
            "expected_version": edited["edit_version"], "replace_content": False,
            "due_at": (due + timedelta(hours=1)).isoformat(),
        }).status_code, 200)
        with psycopg.connect(self.database) as db:
            db.execute("UPDATE post_schedule SET due_at=now()-interval '1 minute'")
        self.assertEqual(self.visitor.get(f"/api/posts/{post['id']}").json()["body"], "已确认")
        current = self.admin.get(path).json()
        self.assertTrue(current["has_revision"])
        self.assertEqual(current["body"], "后来写的内容")
        self.assertIsNone(current["due_at"])
        self.assertEqual(self.save(edited, "过期请求").status_code, 409)

    # 连续自动保存合并，恢复历史时仍保留本次输入。
    def test_auto_history_and_recovery(self):
        post = self.create_post()
        path = f"/api/admin/posts/{post['id']}"
        for body in ("第一次", "第二次"):
            post = self.admin.put(path, json={
                "title": post["title"], "body": body, "auto": True, "expected_version": post["edit_version"],
            }).json()
        records = self.admin.get(path + "/history").json()
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["snapshot"]["body"], "第二次")
        recovered = self.admin.put(path, json={
            "title": post["title"], "body": "尚未保存", "restore_id": records[-1]["id"],
            "expected_version": post["edit_version"],
        })
        self.assertEqual(recovered.json()["body"], "原正文")
        self.assertEqual(self.admin.get(path + "/history").json()[1]["snapshot"]["body"], "尚未保存")

    # 用内存对象代替远端私有桶，验证失败不挤占成功备份的保留名额。
    def test_backup_retention_after_failed_upload(self):
        from main import connect_db
        from operations import run_job, start_job

        parts = {}
        def fake_storage(path, data=None, method="GET"):
            if path.startswith("bucket/"):
                return b'{"public":false}'
            if method == "DELETE":
                for key in json.loads(data)["prefixes"]:
                    parts.pop(key, None)
                return b"[]"
            key = path.split("blog-backups/")[1]
            if method == "POST":
                parts[key] = data
            return parts[key]

        def build(post_id, for_job):
            return io.BytesIO(b"backup")

        with patch("operations.storage", side_effect=fake_storage):
            for _ in range(4):
                run_job(connect_db, build, start_job(connect_db, "tester"))
            self.assertEqual(len(parts), 3)
            original = parts.copy()
            with patch("operations.part", return_value=b"corrupt"), self.assertRaises(ValueError):
                run_job(connect_db, build, start_job(connect_db, "tester"))
            self.assertEqual(parts, original)
            results = self.admin.get("/api/admin/backups").json()
            self.assertEqual(results[0]["state"], "failed")
            self.assertEqual(sum(row["state"] == "success" for row in results), 3)

    def test_deepseek_errors_guide_admin(self):
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-only", "DEEPSEEK_MODEL": "deepseek-flash"}):
            for upstream, status, message in (
                (401, 502, "密钥"), (402, 502, "余额"), (429, 429, "频繁"), (404, 502, "模型"),
            ):
                with self.subTest(upstream=upstream), patch(
                    "main.urlopen", side_effect=HTTPError("https://api.deepseek.com/responses", upstream, "", {}, None)
                ):
                    failure = self.admin.post("/api/admin/writing-suggestions", json={"body": "测试正文"})
                    self.assertEqual(failure.status_code, status)
                    self.assertIn(message, failure.json()["detail"])
            suggestions = {"title": "标题", "summary": "摘要", "tags": ["博客"]}
            response = {"output": [{"type": "message", "content": [
                {"type": "output_text", "text": json.dumps(suggestions)},
            ]}]}
            with patch("main.urlopen", return_value=io.BytesIO(json.dumps(response).encode())):
                self.assertEqual(self.admin.post(
                    "/api/admin/writing-suggestions", json={"body": "测试正文"},
                ).json(), suggestions)


if __name__ == "__main__":
    unittest.main()
