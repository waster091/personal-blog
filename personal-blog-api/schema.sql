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

-- 分类只存一份名称。删除分类只解除文章关联。
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) BETWEEN 1 AND 50)
);
ALTER TABLE posts
    ADD COLUMN IF NOT EXISTS category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS pinned BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS private BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE post_revisions
    ADD COLUMN IF NOT EXISTS category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL;

-- 预约内容独立于正在编辑的版本。历史记录存当时的完整可编辑内容。
CREATE TABLE IF NOT EXISTS post_schedule (
    post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,
    due_at TIMESTAMPTZ NOT NULL,
    snapshot JSONB NOT NULL,
    source_version INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS schedule_due_idx ON post_schedule(due_at);
CREATE TABLE IF NOT EXISTS post_history (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    kind TEXT NOT NULL,
    snapshot JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS history_post_idx ON post_history(post_id, id DESC);

-- 管理操作和模型使用量仅记录必要元数据。
CREATE TABLE IF NOT EXISTS blog_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS ai_calls (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    task TEXT NOT NULL,
    success BOOLEAN NOT NULL,
    input_tokens BIGINT,
    output_tokens BIGINT
);
CREATE INDEX IF NOT EXISTS ai_calls_created_idx ON ai_calls(created_at);
ALTER TABLE blog_images
    ADD COLUMN IF NOT EXISTS upload_request UUID UNIQUE,
    ADD COLUMN IF NOT EXISTS bytes BIGINT,
    ADD COLUMN IF NOT EXISTS display_url TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS thumb_url TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS derivative_bytes BIGINT NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS blog_backups (
    id UUID PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    state TEXT NOT NULL CHECK (state IN ('running','success','failed','expired')),
    bytes BIGINT NOT NULL DEFAULT 0,
    parts INTEGER NOT NULL DEFAULT 0,
    digest TEXT,
    message TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS backup_single_job ON blog_backups(state) WHERE state='running';

-- Supabase 中仅由 FastAPI 所用的表所有者连接操作，关闭匿名直读。
ALTER TABLE posts ENABLE ROW LEVEL SECURITY;
ALTER TABLE post_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE admins ENABLE ROW LEVEL SECURITY;
ALTER TABLE admin_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE categories ENABLE ROW LEVEL SECURITY;
ALTER TABLE post_schedule ENABLE ROW LEVEL SECURITY;
ALTER TABLE post_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE blog_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE blog_backups ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_calls ENABLE ROW LEVEL SECURITY;

-- 为升级前的文章建立第一份历史记录，不重复导入。
INSERT INTO post_history(post_id, kind, snapshot)
SELECT p.id, '初始版本', jsonb_build_object(
    'title', coalesce(r.title,p.title), 'body', coalesce(r.body,p.body),
    'tags', coalesce(r.tags,p.tags), 'summary', coalesce(r.summary,p.summary),
    'cover', coalesce(r.cover,p.cover),
    'category_id', CASE WHEN r.post_id IS NULL THEN p.category_id ELSE r.category_id END)
FROM posts p LEFT JOIN post_revisions r ON p.id=r.post_id
WHERE NOT EXISTS (SELECT 1 FROM post_history h WHERE h.post_id=p.id);

-- 首次在数据库已到期后访问时兑现预约，锁住文章后再次确认预约有效。
CREATE OR REPLACE FUNCTION publish_due_posts() RETURNS void
LANGUAGE plpgsql SECURITY INVOKER AS $$
DECLARE
    item RECORD;
    job post_schedule%ROWTYPE;
    snapshot_data posts%ROWTYPE;
BEGIN
    FOR item IN
        SELECT p.* FROM posts p JOIN post_schedule s ON s.post_id=p.id
        WHERE s.due_at <= now() ORDER BY p.id FOR UPDATE OF p
    LOOP
        DELETE FROM post_schedule WHERE post_id=item.id AND due_at <= now() RETURNING * INTO job;
        IF NOT FOUND OR item.private OR item.deleted_at IS NOT NULL THEN CONTINUE; END IF;
        SELECT * INTO snapshot_data FROM jsonb_populate_record(NULL::posts, job.snapshot);
        -- 预约后继续写的草稿变成待发布修改。已有文章保留新的修改稿。
        IF item.status='draft' AND job.source_version <> item.edit_version THEN
            INSERT INTO post_revisions(post_id,title,body,tags,summary,cover,category_id)
            VALUES(item.id,item.title,item.body,item.tags,item.summary,item.cover,item.category_id)
            ON CONFLICT (post_id) DO NOTHING;
        ELSIF item.edit_version = job.source_version THEN
            DELETE FROM post_revisions WHERE post_id=item.id;
        END IF;
        UPDATE posts SET
            title=snapshot_data.title, body=snapshot_data.body, tags=snapshot_data.tags,
            summary=snapshot_data.summary, cover=snapshot_data.cover,
            category_id=(SELECT id FROM categories WHERE id=snapshot_data.category_id),
            status='published', published_at=coalesce(item.published_at,job.due_at),
            updated_at=now(), edit_version=edit_version+1
        WHERE id=item.id;
        INSERT INTO post_history(post_id, kind, snapshot) VALUES(item.id,'定时发布',job.snapshot);
        DELETE FROM post_history WHERE id IN (
            SELECT id FROM post_history WHERE post_id=item.id ORDER BY id DESC OFFSET 30
        );
        INSERT INTO blog_events(actor,action,detail) VALUES('系统','定时发布',item.id::text);
    END LOOP;
END;
$$;
REVOKE EXECUTE ON FUNCTION publish_due_posts() FROM PUBLIC;
COMMIT;
