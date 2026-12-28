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


-- 摘要和封面属于各自版本，空字符串表示由正文生成摘要或不显示封面。
ALTER TABLE posts
    ADD COLUMN IF NOT EXISTS summary TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS cover TEXT NOT NULL DEFAULT '';
ALTER TABLE post_revisions
    ADD COLUMN IF NOT EXISTS summary TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS cover TEXT NOT NULL DEFAULT '';

-- 单作者站点共用一份公开资料。管理员的登录信息另表保存。
CREATE TABLE IF NOT EXISTS blog_site (
    singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
    nickname TEXT NOT NULL DEFAULT '',
    bio TEXT NOT NULL DEFAULT '',
    avatar TEXT NOT NULL DEFAULT '',
    github TEXT NOT NULL DEFAULT '',
    background TEXT NOT NULL DEFAULT '',
    signature TEXT NOT NULL DEFAULT '',
    show_profile BOOLEAN NOT NULL DEFAULT TRUE,
    show_tags BOOLEAN NOT NULL DEFAULT TRUE,
    show_banner BOOLEAN NOT NULL DEFAULT TRUE
);
INSERT INTO blog_site DEFAULT VALUES ON CONFLICT DO NOTHING;

-- 图库隐藏只改变选择器的可见性。已有文章继续引用原文件。
CREATE TABLE IF NOT EXISTS blog_images (
    url TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    hidden BOOLEAN NOT NULL DEFAULT FALSE,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- 兼容启用图库前上传、写入旧文章和修改稿的图片。
INSERT INTO blog_images (url, name)
SELECT DISTINCT m[1], split_part(m[1], '/', 4)
FROM (SELECT body FROM posts UNION ALL SELECT body FROM post_revisions) AS content
CROSS JOIN LATERAL regexp_matches(body,
    '!\[[^]]*\]\((/api/images/[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\.(?:png|webp|jpg))\)', 'g') AS m
ON CONFLICT DO NOTHING;

-- 按北京时间去重，长期只需保留每日汇总。
CREATE TABLE IF NOT EXISTS blog_reads (
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    day DATE NOT NULL,
    views BIGINT NOT NULL DEFAULT 0,
    PRIMARY KEY (post_id, day)
);
CREATE TABLE IF NOT EXISTS blog_readers (
    day DATE NOT NULL,
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    reader UUID NOT NULL,
    PRIMARY KEY (day, post_id, reader)
);
CREATE INDEX IF NOT EXISTS blog_readers_post_idx ON blog_readers(post_id);
CREATE INDEX IF NOT EXISTS blog_reads_day_idx ON blog_reads(day);
CREATE INDEX IF NOT EXISTS posts_public_order_idx ON posts(published_at DESC NULLS LAST, id DESC)
    WHERE status = 'published' AND deleted_at IS NULL;

-- 博客使用 FastAPI 的数据库连接，由表所有者执行读写。
ALTER TABLE blog_site ENABLE ROW LEVEL SECURITY;
ALTER TABLE blog_images ENABLE ROW LEVEL SECURITY;
ALTER TABLE blog_reads ENABLE ROW LEVEL SECURITY;
ALTER TABLE blog_readers ENABLE ROW LEVEL SECURITY;

COMMIT;