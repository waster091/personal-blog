# 博客回归测试：用独立 PostgreSQL schema 验证公开权限、编辑冲突、幂等保存和备份恢复。
import base64
import io
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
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
