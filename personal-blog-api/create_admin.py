from getpass import getpass

from pwdlib import PasswordHash

from main import connect_db


def main():
    username = input("管理员用户名：").strip()
    password = getpass("设置管理员密码：")
    confirmation = getpass("再输入一次管理员密码：")

    if not username or not password:
        print("用户名和密码不能为空。")
        return

    if password != confirmation:
        print("两次密码不一致，请重新运行脚本。")
        return

    # 只把生成的哈希写入数据库。
    password_hash = PasswordHash.recommended().hash(password)

    # 复用 FastAPI 的数据库连接配置。with 正常结束时会提交写入。
    with connect_db() as connection:
        result = connection.execute(
            """
            INSERT INTO admins (username, password_hash)
            VALUES (%s, %s)
            ON CONFLICT (username) DO NOTHING
            RETURNING id
            """,
            (username, password_hash),
        ).fetchone()

    if result is None:
        print("这个用户名已经存在。")
    else:
        print(f"管理员账号已创建，编号为 {result['id']}。")


if __name__ == "__main__":
    main()