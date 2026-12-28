# 站点运维：密码、日志、服务状态和可校验的私有分片备份。
import hashlib
import json
import os
from tempfile import SpooledTemporaryFile
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from editor import log_event


class PasswordChange(BaseModel):
    old_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


# 使用与图片服务相同的服务端凭据，备份文件存入独立私有桶。
def storage(path, data=None, method="GET"):
    url = os.environ["SUPABASE_URL"].rstrip("/") + "/storage/v1/" + path
    headers = {"apikey": os.environ["SUPABASE_SECRET_KEY"]}
    if data is not None:
        headers["Content-Type"] = "application/json" if method == "DELETE" else "application/octet-stream"
    with urlopen(Request(url, data=data, headers=headers, method=method), timeout=35) as response:
        return response.read()


def private_bucket(name):
    metadata = json.loads(storage("bucket/" + name))
    if metadata.get("public") is not False:
        raise ValueError("存储桶必须私有")


def remove_parts(job_id, count):
    for start in range(0, count, 100):
        keys = [f"{job_id}/{i}" for i in range(start, min(start+100, count))]
        storage("object/blog-backups", json.dumps({"prefixes": keys}).encode(), "DELETE")


# 用数据库唯一约束阻止手动和定时任务同时打包。
def start_job(connect_db, actor):
    job = uuid4()
    with connect_db() as db:
        db.execute("""
            UPDATE blog_backups SET state='failed',finished_at=now(),message='任务超时，请重试'
            WHERE state='running' AND started_at<now()-interval '2 hours'
        """)
        if not db.execute("""
            INSERT INTO blog_backups(id,state) VALUES (%s,'running') ON CONFLICT DO NOTHING
        """,(job,)).rowcount:
            raise HTTPException(409, "已有备份正在执行")
        log_event(db, actor, "开始全站备份", job)
    return job


def part(job, number):
    return storage(f"object/authenticated/blog-backups/{job}/{number}")


def run_job(connect_db, build, job):
    parts = size = 0
    digest = hashlib.sha256()
    try:
        private_bucket("blog-backups")
        with build(None, for_job=True) as archive:
            while data := archive.read(4 * 1024 * 1024):
                index = parts
                parts += 1
                storage(f"object/blog-backups/{job}/{index}", data, "POST")
                if part(job,index) != data:
                    raise ValueError("分片校验失败")
                digest.update(data)
                size += len(data)
        with connect_db() as db:
            updated = db.execute("""
                UPDATE blog_backups SET state='success',finished_at=now(),bytes=%s,parts=%s,digest=%s
                WHERE id=%s AND state='running'
            """,(size,parts,digest.hexdigest(),job))
            if not updated.rowcount:
                raise ValueError("备份已超时")
            log_event(db, "系统", "备份成功", job)
    except Exception as error:
        with connect_db() as db:
            failed = db.execute("""
                UPDATE blog_backups SET state='failed',finished_at=now(),message=%s
                WHERE id=%s AND state='running'
            """, ("打包或存储失败，请检查图片、私有桶和容量。"+type(error).__name__, job))
            if failed.rowcount:
                log_event(db, "系统", "备份失败", job)
        if parts and failed.rowcount:
            remove_parts(job, parts)
        raise

    # 新副本确认完整后才清理第四份及更早的副本。
    with connect_db() as db:
        old = db.execute("""
            SELECT id,parts FROM blog_backups WHERE state='success'
            ORDER BY finished_at DESC OFFSET 3
        """).fetchall()
    for item in old:
        try:
            remove_parts(item["id"],item["parts"])
        except OSError:
            with connect_db() as db:
                log_event(db, "系统", "旧备份清理失败，下次重试", item["id"])
            continue
        with connect_db() as db:
            db.execute("UPDATE blog_backups SET state='expired' WHERE id=%s", (item["id"],))


# 下载之前逐片核对完整性，避免返回半个 ZIP。
def restore_stream(row):
    result = SpooledTemporaryFile(max_size=8*1024*1024, mode="w+b")
    digest = hashlib.sha256()
    try:
        for i in range(row["parts"]):
            chunk = part(row["id"], i)
            digest.update(chunk)
            result.write(chunk)
        if result.tell() != row["bytes"] or digest.hexdigest() != row["digest"]:
            raise ValueError("校验失败")
        result.seek(0)
    except Exception:
        result.close()
        raise HTTPException(502, "备份读取或校验失败，请重试") from None

    def chunks():
        with result:
            while data := result.read(65536):
                yield data

    return StreamingResponse(chunks(), media_type="application/zip",headers={
        "Cache-Control": "no-store",
        "Content-Disposition": f"attachment; filename=blog-{row['id']}.zip",
    })


def operations_router(connect_db, get_admin, hasher, build):
    router = APIRouter(prefix="/api/admin")

    @router.put("/password")
    def password(data: PasswordChange, response: Response, admin=Depends(get_admin)):
        with connect_db() as db:
            row = db.execute("SELECT password_hash FROM admins WHERE id=%s", (admin["id"],)).fetchone()
        if not hasher.verify(data.old_password,row["password_hash"]):
            raise HTTPException(422, "原密码不正确")
        if data.old_password == data.new_password:
            raise HTTPException(422, "请设置不同的新密码")
        encoded = hasher.hash(data.new_password)
        with connect_db() as db:
            if not db.execute("UPDATE admins SET password_hash=%s WHERE id=%s AND password_hash=%s",
                              (encoded,admin["id"],row["password_hash"])).rowcount:
                raise HTTPException(409, "密码已改变，请重新登录")
            db.execute("DELETE FROM admin_sessions WHERE admin_id=%s",(admin["id"],))
            log_event(db,admin["username"],"修改密码")
        response.delete_cookie("admin_session",path="/api/admin")
        return {"ok": True}

    @router.get("/events")
    def events(before: int | None = None, admin=Depends(get_admin)):
        with connect_db() as db:
            return db.execute("""
                SELECT * FROM blog_events WHERE (%s::bigint IS NULL OR id<%s)
                ORDER BY id DESC LIMIT 50
            """,(before,before)).fetchall()

    @router.get("/health")
    def health(admin=Depends(get_admin)):
        result = {"后端":"正常","数据库":"正常",
                  "AI 配置":"已配置" if all(os.getenv(key,"").strip() for key in
                                      ("DEEPSEEK_API_KEY","DEEPSEEK_MODEL")) else "缺少配置"}
        for name,bucket in (("图片存储","blog-images"),("备份存储","blog-backups")):
            try:
                private_bucket(bucket)
                result[name] = "可访问"
            except Exception:
                result[name] = "请检查私有桶和凭据"
        return result

    @router.get("/backups")
    def backups(admin=Depends(get_admin)):
        with connect_db() as db:
            db.execute("""
                UPDATE blog_backups SET state='failed',finished_at=now(),message='任务超时，请重试'
                WHERE state='running' AND started_at<now()-interval '2 hours'
            """)
            return db.execute("SELECT * FROM blog_backups ORDER BY started_at DESC LIMIT 100").fetchall()

    @router.post("/backups",status_code=202)
    def begin(tasks: BackgroundTasks, admin=Depends(get_admin)):
        job = start_job(connect_db,admin["username"])
        tasks.add_task(run_job,connect_db,build,job)
        return {"id":job}

    @router.get("/backups/{job}")
    def download(job: UUID, admin=Depends(get_admin)):
        with connect_db() as db:
            row = db.execute("SELECT * FROM blog_backups WHERE id=%s AND state='success'",(job,)).fetchone()
        if not row:
            raise HTTPException(404, "备份不可用")
        return restore_stream(row)

    return router
