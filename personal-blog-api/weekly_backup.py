# 独立备份入口：由 GitHub Actions 定时执行，复用网站的 ZIP 和校验流程。
from main import build_post_backup, connect_db
from operations import run_job, start_job

if __name__ == "__main__":
    job = start_job(connect_db, "每周备份")
    run_job(connect_db, build_post_backup, job)
