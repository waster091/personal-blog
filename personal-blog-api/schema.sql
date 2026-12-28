-- 博客数据库初始化：创建文章、修改稿、管理员和登录会话所需的表。
BEGIN;

-- 保存未发布的草稿和访客可读的公开文章。
CREATE TABLE IF NOT EXISTS posts (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'published'))
);

-- 保存已发布文章的待发布修改，每篇最多一份。
CREATE TABLE IF NOT EXISTS post_revisions (
    post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    body TEXT NOT NULL
);

-- 保存管理员用户名和密码哈希。
CREATE TABLE IF NOT EXISTS admins (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
);

-- 保存登录令牌的哈希、关联的管理员和过期时间。
CREATE TABLE IF NOT EXISTS admin_sessions (
    token_hash TEXT PRIMARY KEY,
    admin_id INTEGER NOT NULL REFERENCES admins(id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL
);

-- 同时支持新数据库和已运行的博客，已有记录的时间可以为空。
ALTER TABLE posts
    ADD COLUMN IF NOT EXISTS published_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS tags TEXT[] NOT NULL DEFAULT '{}',
    -- 有删除时间的草稿留在回收站，清空时间即可恢复。
    ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ,
    -- 每次修改已保存内容或状态时递增，让打开旧版本的编辑器可以检测冲突。
    ADD COLUMN IF NOT EXISTS edit_version INTEGER NOT NULL DEFAULT 1,
    -- 同一次首次保存多次送达时，只创建一篇草稿。
    ADD COLUMN IF NOT EXISTS create_request_id UUID;

CREATE UNIQUE INDEX IF NOT EXISTS posts_create_request_id_key ON posts (create_request_id);

ALTER TABLE post_revisions
    ADD COLUMN IF NOT EXISTS tags TEXT[] NOT NULL DEFAULT '{}';

COMMIT;