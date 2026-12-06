-- ============================================================
-- 题目二：智能课程管理与学习知识库系统  ——  数据库 DDL
-- 数据库: SeekDB (embedded mode, via seekdb 1.4.0.dev2)
-- ============================================================
-- 使用方式: seekdb.connect(database='project2', autocommit=True)
--         然后 cursor.execute(open('schema.sql').read())
-- 或先 cursor.execute('CREATE DATABASE project2') 再连接

CREATE DATABASE IF NOT EXISTS project2;
USE project2;

-- ------------------------------------------------------------
-- 1. user: 教师 / 学生账户
-- ------------------------------------------------------------
DROP TABLE IF EXISTS qa_citation;
DROP TABLE IF EXISTS qa_log;
DROP TABLE IF EXISTS chunk_term;
DROP TABLE IF EXISTS doc_chunk;
DROP TABLE IF EXISTS note;
DROP TABLE IF EXISTS material;
DROP TABLE IF EXISTS enrollment;
DROP TABLE IF EXISTS course;
DROP TABLE IF EXISTS user;

CREATE TABLE user (
    user_id        INT AUTO_INCREMENT PRIMARY KEY,
    username       VARCHAR(50)  NOT NULL,
    password_hash  VARCHAR(255) NOT NULL,
    role           VARCHAR(20)  NOT NULL CHECK (role IN ('teacher', 'student')),
    real_name      VARCHAR(50)  NOT NULL,
    email          VARCHAR(100),
    created_at     DATETIME     DEFAULT CURRENT_TIMESTAMP,

    UNIQUE (username)
) ENGINE=InnoDB;   -- SeekDB 兼容 MySQL 语法, ENGINE 可省略

-- ------------------------------------------------------------
-- 2. course: 课程, 含容量约束
-- ------------------------------------------------------------
CREATE TABLE course (
    course_id  INT AUTO_INCREMENT PRIMARY KEY,
    name       VARCHAR(100) NOT NULL,
    teacher_id INT          NOT NULL,                 -- 授课教师 → user.user_id
    capacity   INT          NOT NULL DEFAULT 30,
    credits    DECIMAL(3,1) NOT NULL DEFAULT 3.0,
    semester   VARCHAR(20)  NOT NULL DEFAULT '2025-2026-1',
    status     VARCHAR(20)  NOT NULL DEFAULT 'active'
                              CHECK (status IN ('active', 'closed', 'cancelled')),
    created_at DATETIME     DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (teacher_id) REFERENCES user(user_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CHECK (capacity > 0)
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 3. enrollment: 选课关系
--    UNIQUE(student_id, course_id) 防重复选课
--    退课不物理删除, 改 status + deleted_at
-- ------------------------------------------------------------
CREATE TABLE enrollment (
    enrollment_id INT AUTO_INCREMENT PRIMARY KEY,
    student_id    INT  NOT NULL,
    course_id     INT  NOT NULL,
    status        VARCHAR(20) NOT NULL DEFAULT 'active'
                              CHECK (status IN ('active', 'dropped')),
    enrolled_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
    dropped_at    DATETIME,

    UNIQUE (student_id, course_id),
    INDEX idx_enrollment_student (student_id),
    INDEX idx_enrollment_course  (course_id),

    FOREIGN KEY (student_id) REFERENCES user(user_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (course_id)  REFERENCES course(course_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 4. material: 教学资料 (教师上传, 课程公开可见)
--    visibility 默认为 course (选课学生可见)
--    软删除: status + deleted_at
-- ------------------------------------------------------------
CREATE TABLE material (
    material_id  INT AUTO_INCREMENT PRIMARY KEY,
    course_id    INT NOT NULL,
    uploader_id  INT NOT NULL,                       -- 必须是该课程的 teacher_id
    title        VARCHAR(255) NOT NULL,
    description  TEXT,
    file_path    VARCHAR(500) NOT NULL,
    file_type    VARCHAR(50)  NOT NULL,              -- pdf / docx / txt / md ...
    file_size    INT          NOT NULL,              -- 字节
    visibility   VARCHAR(20)  NOT NULL DEFAULT 'course'
                              CHECK (visibility IN ('course', 'private')),
    status       VARCHAR(20)  NOT NULL DEFAULT 'active'
                              CHECK (status IN ('active', 'deleted')),
    deleted_at   DATETIME,
    created_at   DATETIME     DEFAULT CURRENT_TIMESTAMP,
    updated_at   DATETIME     DEFAULT CURRENT_TIMESTAMP
                              ON UPDATE CURRENT_TIMESTAMP,

    FOREIGN KEY (course_id)   REFERENCES course(course_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (uploader_id) REFERENCES user(user_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,

    -- uploader_id 必须是 course 的 teacher_id (应用层校验 + 文档索引)
    CHECK (file_size >= 0 AND file_size <= 50 * 1024 * 1024),   -- 50MB 上限

    INDEX idx_material_course   (course_id, status),
    INDEX idx_material_uploader (uploader_id)
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 5. note: 学生个人笔记 (仅本人可见)
-- ------------------------------------------------------------
CREATE TABLE note (
    note_id    INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT          NOT NULL,
    course_id  INT          NOT NULL,               -- 关联课程, 用于 RAG 上下文过滤
    title      VARCHAR(255) NOT NULL,
    content    TEXT         NOT NULL,
    created_at DATETIME     DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME     DEFAULT CURRENT_TIMESTAMP
                              ON UPDATE CURRENT_TIMESTAMP,

    INDEX idx_note_student_course (student_id, course_id),

    FOREIGN KEY (student_id) REFERENCES user(user_id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    FOREIGN KEY (course_id)  REFERENCES course(course_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 6. doc_chunk: 知识索引 (RAG 的地基)
--    每个 chunk 必须同时携带:
--      source_type + source_id  → 追溯来源
--      course_id + owner_id + visibility → 权限过滤下推
--    VECTOR(384): 若换用 BGE-small-zh-v1.5 则为 512
--    这里留成 384, P4 确定 embedding 模型时对齐
-- ------------------------------------------------------------
CREATE TABLE doc_chunk (
    chunk_id      INT AUTO_INCREMENT PRIMARY KEY,
    source_type   VARCHAR(20) NOT NULL
                    CHECK (source_type IN ('material', 'note')),
    source_id     INT         NOT NULL,              -- material_id 或 note_id
    owner_id      INT         NOT NULL,              -- 归属人: material.uploader_id / note.student_id
    course_id     INT         NOT NULL,
    visibility    VARCHAR(20) NOT NULL                -- 继承自 source
                    CHECK (visibility IN ('course', 'private')),
    chunk_index   INT         NOT NULL,               -- 同 source 内的序号, 用于去重
    content       TEXT        NOT NULL,
    embedding     VECTOR(384) NOT NULL,
    created_at    DATETIME    DEFAULT CURRENT_TIMESTAMP,

    -- 业务去重: 同一 source 的同一 index 只保留一条
    UNIQUE (source_type, source_id, chunk_index),

    INDEX idx_chunk_course_owner (course_id, owner_id, visibility),
    INDEX idx_chunk_source (source_type, source_id)
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 6.1 chunk_term: 倒排索引 (混合检索的词法分支)
--     与 doc_chunk 同生命周期: chunk 删除时级联删除词项,
--     避免重建索引后残留旧词项导致关键词召回脏数据.
-- ------------------------------------------------------------
CREATE TABLE chunk_term (
    chunk_id INT         NOT NULL,
    term     VARCHAR(50) NOT NULL,     -- 中文二元组 / 英文数字词
    tf       INT         NOT NULL DEFAULT 1,

    PRIMARY KEY (chunk_id, term),

    FOREIGN KEY (chunk_id) REFERENCES doc_chunk(chunk_id)
        ON DELETE CASCADE ON UPDATE CASCADE,

    INDEX idx_term (term)               -- 关键词检索: WHERE term IN (...)
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 7. qa_log: 问答日志
-- ------------------------------------------------------------
CREATE TABLE qa_log (
    qa_id      INT AUTO_INCREMENT PRIMARY KEY,
    asker_id   INT         NOT NULL,
    question   TEXT        NOT NULL,
    answer     TEXT        NOT NULL,
    created_at DATETIME    DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (asker_id) REFERENCES user(user_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 8. qa_citation: 问答 → 引用来源的溯源快照
--    不直接外键 doc_chunk: chunk 在重建索引/笔记编辑时会被删除重插,
--    chunk_id 会变; 这里用 source_type + source_id + chunk_index 做稳定锚点,
--    保证历史问答的引用不会因重建索引而丢失. chunk_id 仅作软关联.
-- ------------------------------------------------------------
CREATE TABLE qa_citation (
    qa_id       INT NOT NULL,
    source_type VARCHAR(20) NOT NULL
                    CHECK (source_type IN ('material', 'note')),
    source_id   INT NOT NULL,
    chunk_index INT NOT NULL,
    chunk_id    INT NULL,                -- 软关联, 指向当时的 doc_chunk
    content_snippet VARCHAR(200),        -- 引用片段快照, 便于溯源展示

    PRIMARY KEY (qa_id, source_type, source_id, chunk_index),

    FOREIGN KEY (qa_id) REFERENCES qa_log(qa_id)
        ON DELETE CASCADE ON UPDATE CASCADE,

    INDEX idx_citation_source (source_type, source_id)
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 9. v_course_stats: 课程容量统计视图
--    对应查询场景: 首页/报表的"已选人数、剩余名额", 避免每处重复写 GROUP BY
-- ------------------------------------------------------------
CREATE OR REPLACE VIEW v_course_stats AS
SELECT c.course_id, c.name, c.teacher_id, c.semester, c.credits, c.capacity,
       COUNT(e.enrollment_id)                 AS enrolled,
       c.capacity - COUNT(e.enrollment_id)    AS remaining
FROM course c
LEFT JOIN enrollment e
       ON c.course_id = e.course_id AND e.status = 'active'
GROUP BY c.course_id, c.name, c.teacher_id, c.semester, c.credits, c.capacity;

-- ------------------------------------------------------------
-- 10. v_material_stats: 资料按课程 / 类型统计视图
--     对应查询场景: 教师资料管理页与答辩演示的分类统计
-- ------------------------------------------------------------
CREATE OR REPLACE VIEW v_material_stats AS
SELECT c.course_id, c.name AS course_name, m.file_type,
       COUNT(*)          AS cnt,
       SUM(m.file_size)  AS total_size
FROM material m
JOIN course c ON m.course_id = c.course_id
WHERE m.status = 'active'
GROUP BY c.course_id, c.name, m.file_type;

-- ============================================================
-- 索引设计说明 (报告里要写为什么)
-- ============================================================
-- idx_enrollment_student:  "我选了哪些课" 高频查询
-- idx_enrollment_course:   "某课选了多少人" 高频聚合
-- idx_material_course:     "某课程有哪些公开资料" 列表
-- idx_material_uploader:   教师管理自己上传的资料
-- idx_note_student_course: 学生按课程查自己的笔记
-- idx_chunk_course_owner:  RAG 权限过滤: course_id IN (...) AND visibility=...
-- idx_chunk_source:        资料/笔记变更时定位待清理 chunk
-- idx_term:                倒排表按词项定位候选 chunk (混合检索的关键词分支)
