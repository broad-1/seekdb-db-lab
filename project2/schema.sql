-- ============================================================
-- 题目二：智能课程管理与学习知识库系统  ——  数据库 DDL
-- 数据库: SeekDB (embedded mode, via seekdb 1.4.0.dev2)
-- ============================================================
-- 使用方式: seekdb.connect(database='project2', autocommit=True)
--         然后 cursor.execute(open('schema.sql').read())
-- 或先 cursor.execute('CREATE DATABASE project2') 再连接
--
-- 建模要点：account 是教师/学生的超类(负责登录与公共属性),
-- student / teacher 是两个子类(1:1 子类型表), 各自携带角色专有属性。
-- 这样既保证了学号/工号在主键层面的全局唯一, 又让"学生总学分"
-- 这类只属于学生的属性有了合法的落点。
-- 学院(院系)是师生共有的属性, 因此放在超类 account.department,
-- 课程用 course.open_department 限定可选学生的学院范围(空=全校开放)。

CREATE DATABASE IF NOT EXISTS project2;
USE project2;

-- 先删视图, 再按"子表 -> 父表"的顺序删表, 避免外键依赖报错
DROP VIEW IF EXISTS v_student_credits;
DROP VIEW IF EXISTS v_material_stats;
DROP VIEW IF EXISTS v_course_stats;

DROP TABLE IF EXISTS qa_citation;
DROP TABLE IF EXISTS qa_log;
DROP TABLE IF EXISTS chunk_term;
DROP TABLE IF EXISTS doc_chunk;
DROP TABLE IF EXISTS student_note;
DROP TABLE IF EXISTS teacher_note;
DROP TABLE IF EXISTS student_material;
DROP TABLE IF EXISTS teacher_material;
DROP TABLE IF EXISTS enroll_log;
DROP TABLE IF EXISTS enrollment;
DROP TABLE IF EXISTS course;
DROP TABLE IF EXISTS student;
DROP TABLE IF EXISTS teacher;
DROP TABLE IF EXISTS account;

-- ------------------------------------------------------------
-- 1. account: 登录账户（超类）
--    学号 / 工号统一作为主键, 跨角色天然不重名;
--    登录只需查这一张表, 不用先猜对方是学生还是教师。
-- ------------------------------------------------------------
CREATE TABLE account (
    username       VARCHAR(50)  PRIMARY KEY,           -- 学号/工号，自然主键
    password_hash  VARCHAR(255) NOT NULL,
    role           VARCHAR(20)  NOT NULL CHECK (role IN ('teacher', 'student')),
    real_name      VARCHAR(50)  NOT NULL,
    department     VARCHAR(100),                       -- 所属学院(师生共有, 放在超类)
    email          VARCHAR(100),
    created_at     DATETIME     DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 2. student: 学生子类（1:1 继承 account）
--    total_credits 是"累计已选学分"的缓存值, 由选课/退课事务维护;
--    每学期 20 学分上限仍按学期实时 SUM 校验, 两者维度不同。
-- ------------------------------------------------------------
CREATE TABLE student (
    username      VARCHAR(50)  PRIMARY KEY,            -- 学号, 同时是外键
    major         VARCHAR(100),                        -- 专业
    grade         VARCHAR(20),                         -- 年级
    total_credits DECIMAL(5,1) NOT NULL DEFAULT 0,     -- 累计已选学分(缓存值)
    created_at    DATETIME     DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (username) REFERENCES account(username)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CHECK (total_credits >= 0)
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 3. teacher: 教师子类（1:1 继承 account）
--    院系已上提到 account.department(师生共有), 这里只留教师专有属性。
-- ------------------------------------------------------------
CREATE TABLE teacher (
    username    VARCHAR(50)  PRIMARY KEY,              -- 工号, 同时是外键
    title       VARCHAR(50),                           -- 职称
    created_at  DATETIME     DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (username) REFERENCES account(username)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 4. course: 课程, 含容量约束
-- ------------------------------------------------------------
CREATE TABLE course (
    course_id  INT AUTO_INCREMENT PRIMARY KEY,
    name       VARCHAR(100) NOT NULL,
    teacher_id VARCHAR(50)  NOT NULL,                 -- 授课教师 → teacher.username
    capacity   INT          NOT NULL DEFAULT 30,
    credits    DECIMAL(3,1) NOT NULL DEFAULT 3.0,
    semester   VARCHAR(20)  NOT NULL DEFAULT '2025-2026-1',
    open_department VARCHAR(100),                     -- 开放学院: 空=全校开放, 非空=仅该学院学生可选
    status     VARCHAR(20)  NOT NULL DEFAULT 'active'
                              CHECK (status IN ('active', 'closed', 'cancelled')),
    created_at DATETIME     DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (teacher_id) REFERENCES teacher(username)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CHECK (capacity > 0)
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 5. enrollment: 选课关系（物理删除）
--    UNIQUE(student_id, course_id) 防重复选课：同一学生对同一门课最多一行。
--    退课直接 DELETE 该行, 因此"有行 == 在选", 不需要状态列:
--      - 容量/学分统计天然只统计在选记录, 不需要额外过滤状态;
--      - "曾经选过、何时退的"由只追加的 enroll_log 承担, 两张表分工:
--        enrollment = 当前状态, enroll_log = 事件流。
-- ------------------------------------------------------------
CREATE TABLE enrollment (
    enrollment_id INT AUTO_INCREMENT PRIMARY KEY,
    student_id    VARCHAR(50)  NOT NULL,
    course_id     INT  NOT NULL,
    enrolled_at   DATETIME DEFAULT CURRENT_TIMESTAMP,  -- 选课时间

    UNIQUE (student_id, course_id),
    INDEX idx_enrollment_student (student_id),
    INDEX idx_enrollment_course  (course_id),

    FOREIGN KEY (student_id) REFERENCES student(username)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (course_id)  REFERENCES course(course_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 5.1 enroll_log: 选课 / 退课操作日志 (追加式审计表, 只 INSERT 不 UPDATE/DELETE)
--    设计原因: enrollment 采用物理删除, 一行只表示"当前在选"; 退课时该行被删除,
--    "曾经选过、什么时候退的"这类历史就只存在于本表. 因此每次成功选课/退课都在
--    同一事务里追加一条记录, 并快照当时的课程名/学分/学期, 即使之后课程改名或
--    改学分, 历史仍准确可追溯.
-- ------------------------------------------------------------
CREATE TABLE enroll_log (
    log_id      INT AUTO_INCREMENT PRIMARY KEY,
    student_id  VARCHAR(50)  NOT NULL,
    course_id   INT          NOT NULL,
    action      VARCHAR(20)  NOT NULL
                              CHECK (action IN ('enroll', 'drop')),
    action_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    course_name VARCHAR(100) NOT NULL,     -- 操作当时课程名快照
    credits     DECIMAL(3,1) NOT NULL,     -- 操作当时学分快照
    semester    VARCHAR(20)  NOT NULL,     -- 操作当时学期快照
    remark      VARCHAR(255),

    FOREIGN KEY (student_id) REFERENCES student(username)
        ON DELETE CASCADE ON UPDATE CASCADE,
    FOREIGN KEY (course_id)  REFERENCES course(course_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,

    INDEX idx_enroll_log_student_time (student_id, action_at),
    INDEX idx_enroll_log_course (course_id)
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 6. teacher_material: 教师上传的课程公共资料
--    去掉了原 material 表的 visibility: 教师资料恒为 'course',
--    "公开/私有"这个维度改由"哪张表"承担, 不再需要可空的状态列。
--    软删除: status + deleted_at
-- ------------------------------------------------------------
CREATE TABLE teacher_material (
    material_id  INT AUTO_INCREMENT PRIMARY KEY,
    course_id    INT NOT NULL,
    uploader_id  VARCHAR(50) NOT NULL,                       -- 必须是该课程的 teacher_id
    title        VARCHAR(255) NOT NULL,
    description  TEXT,
    file_path    VARCHAR(500) NOT NULL,
    file_type    VARCHAR(50)  NOT NULL,              -- pdf / docx / txt / md ...
    file_size    INT          NOT NULL,              -- 字节
    status       VARCHAR(20)  NOT NULL DEFAULT 'active'
                              CHECK (status IN ('active', 'deleted')),
    deleted_at   DATETIME,
    created_at   DATETIME     DEFAULT CURRENT_TIMESTAMP,
    updated_at   DATETIME     DEFAULT CURRENT_TIMESTAMP
                              ON UPDATE CURRENT_TIMESTAMP,

    FOREIGN KEY (course_id)   REFERENCES course(course_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (uploader_id) REFERENCES teacher(username)
        ON DELETE RESTRICT ON UPDATE CASCADE,

    -- uploader_id 必须是 course 的 teacher_id (应用层校验 + 文档索引)
    CHECK (file_size >= 0 AND file_size <= 50 * 1024 * 1024),   -- 50MB 上限

    INDEX idx_tmaterial_course   (course_id, status),
    INDEX idx_tmaterial_uploader (uploader_id)
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 7. student_material: 学生上传的私有学习资料
--    恒为私有: 只有上传者本人可见, 因此也不需要 visibility 列。
-- ------------------------------------------------------------
CREATE TABLE student_material (
    material_id  INT AUTO_INCREMENT PRIMARY KEY,
    course_id    INT NOT NULL,
    uploader_id  VARCHAR(50) NOT NULL,                -- → student(username)
    title        VARCHAR(255) NOT NULL,
    description  TEXT,
    file_path    VARCHAR(500) NOT NULL,
    file_type    VARCHAR(50)  NOT NULL,
    file_size    INT          NOT NULL,
    status       VARCHAR(20)  NOT NULL DEFAULT 'active'
                              CHECK (status IN ('active', 'deleted')),
    deleted_at   DATETIME,
    created_at   DATETIME     DEFAULT CURRENT_TIMESTAMP,
    updated_at   DATETIME     DEFAULT CURRENT_TIMESTAMP
                              ON UPDATE CURRENT_TIMESTAMP,

    FOREIGN KEY (course_id)   REFERENCES course(course_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    FOREIGN KEY (uploader_id) REFERENCES student(username)
        ON DELETE RESTRICT ON UPDATE CASCADE,

    CHECK (file_size >= 0 AND file_size <= 50 * 1024 * 1024),

    INDEX idx_smaterial_course   (course_id, status),
    INDEX idx_smaterial_uploader (uploader_id)
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 8. student_note: 学生个人笔记 (仅本人可见)
-- ------------------------------------------------------------
CREATE TABLE student_note (
    note_id    INT AUTO_INCREMENT PRIMARY KEY,
    student_id VARCHAR(50)  NOT NULL,
    course_id  INT          NOT NULL,               -- 关联课程, 用于 RAG 上下文过滤
    title      VARCHAR(255) NOT NULL,
    content    TEXT         NOT NULL,
    created_at DATETIME     DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME     DEFAULT CURRENT_TIMESTAMP
                              ON UPDATE CURRENT_TIMESTAMP,

    INDEX idx_snote_student_course (student_id, course_id),

    FOREIGN KEY (student_id) REFERENCES student(username)
        ON DELETE CASCADE ON UPDATE CASCADE,
    FOREIGN KEY (course_id)  REFERENCES course(course_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 9. teacher_note: 教师个人备课笔记 (仅本人可见)
--    与学生笔记分表: 归属人外键指向不同的子类表,
--    避免出现"note.student_id 却指向一个教师"这种无法约束的脏数据。
-- ------------------------------------------------------------
CREATE TABLE teacher_note (
    note_id    INT AUTO_INCREMENT PRIMARY KEY,
    teacher_id VARCHAR(50)  NOT NULL,
    course_id  INT          NOT NULL,
    title      VARCHAR(255) NOT NULL,
    content    TEXT         NOT NULL,
    created_at DATETIME     DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME     DEFAULT CURRENT_TIMESTAMP
                              ON UPDATE CURRENT_TIMESTAMP,

    INDEX idx_tnote_teacher_course (teacher_id, course_id),

    FOREIGN KEY (teacher_id) REFERENCES teacher(username)
        ON DELETE CASCADE ON UPDATE CASCADE,
    FOREIGN KEY (course_id)  REFERENCES course(course_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 10. doc_chunk: 知识索引 (RAG 的地基)
--    每个 chunk 必须同时携带:
--      source_type + source_id  → 追溯来源 (四类来源之一)
--      course_id + owner_id + visibility → 权限过滤下推
--    VECTOR(384): 与 pyseekdb 内置嵌入模型维度严格一致
-- ------------------------------------------------------------
CREATE TABLE doc_chunk (
    chunk_id      INT AUTO_INCREMENT PRIMARY KEY,
    source_type   VARCHAR(20) NOT NULL
                    CHECK (source_type IN ('teacher_material', 'student_material',
                                           'student_note', 'teacher_note')),
    source_id     INT         NOT NULL,              -- 对应来源表的主键
    owner_id      VARCHAR(50) NOT NULL,              -- 归属人账号
    course_id     INT         NOT NULL,
    visibility    VARCHAR(20) NOT NULL                -- 继承自来源: 公共资料 course, 私人内容 private
                    CHECK (visibility IN ('course', 'private')),
    chunk_index   INT         NOT NULL,               -- 同 source 内的序号, 用于去重
    content       TEXT        NOT NULL,                -- 文本内容 (原始文本)
    embedding     VECTOR(384) NOT NULL,
    created_at    DATETIME    DEFAULT CURRENT_TIMESTAMP,

    -- 业务去重: 同一 source 的同一 index 只保留一条
    UNIQUE (source_type, source_id, chunk_index),

    INDEX idx_chunk_course_owner (course_id, owner_id, visibility),
    INDEX idx_chunk_source (source_type, source_id)
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 10.1 chunk_term: 倒排索引 (混合检索的词法分支)
--     与 doc_chunk 同生命周期: chunk 删除时级联删除词项,
--     避免重建索引后残留旧词项导致关键词召回脏数据.
-- ------------------------------------------------------------
CREATE TABLE chunk_term (
    chunk_id INT         NOT NULL,      -- 关联的 chunk 主键
    term     VARCHAR(50) NOT NULL,     -- 中文二元组 / 英文数字词
    tf       INT         NOT NULL DEFAULT 1, -- 词频统计, 用于后续的 TF-IDF 计算

    PRIMARY KEY (chunk_id, term),

    FOREIGN KEY (chunk_id) REFERENCES doc_chunk(chunk_id)
        ON DELETE CASCADE ON UPDATE CASCADE,

    INDEX idx_term (term)               -- 关键词检索: WHERE term IN (...)
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 11. qa_log: 问答日志
--     asker_id → account: 教师和学生都可以提问, 所以指向超类而非某个子类。
-- ------------------------------------------------------------
CREATE TABLE qa_log (
    qa_id      INT AUTO_INCREMENT PRIMARY KEY,
    asker_id   VARCHAR(50) NOT NULL,
    question   TEXT        NOT NULL,
    answer     TEXT        NOT NULL,
    created_at DATETIME    DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (asker_id) REFERENCES account(username)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ------------------------------------------------------------
-- 12. qa_citation: 问答 → 引用来源的溯源快照
--    不直接外键 doc_chunk: chunk 在重建索引/笔记编辑时会被删除重插,
--    chunk_id 会变; 这里用 source_type + source_id + chunk_index 做稳定锚点,
--    保证历史问答的引用不会因重建索引而丢失. chunk_id 仅作软关联.
-- ------------------------------------------------------------
CREATE TABLE qa_citation (
    qa_id       INT NOT NULL,
    source_type VARCHAR(20) NOT NULL
                    CHECK (source_type IN ('teacher_material', 'student_material',
                                           'student_note', 'teacher_note')),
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
-- 13. v_course_stats: 课程容量统计视图
--    对应查询场景: 首页/报表的"已选人数、剩余名额", 避免每处重复写 GROUP BY
-- ------------------------------------------------------------
CREATE OR REPLACE VIEW v_course_stats AS
SELECT c.course_id, c.name, c.teacher_id, c.semester, c.credits, c.capacity,
       COUNT(e.enrollment_id)                 AS enrolled,
       c.capacity - COUNT(e.enrollment_id)    AS remaining
FROM course c
LEFT JOIN enrollment e
       ON c.course_id = e.course_id
GROUP BY c.course_id, c.name, c.teacher_id, c.semester, c.credits, c.capacity;

-- ------------------------------------------------------------
-- 14. v_material_stats: 教师资料按课程 / 类型统计视图
--     对应查询场景: 教师资料管理页与答辩演示的分类统计
-- ------------------------------------------------------------
CREATE OR REPLACE VIEW v_material_stats AS
SELECT c.course_id, c.name AS course_name, m.file_type,
       COUNT(*)          AS cnt,
       SUM(m.file_size)  AS total_size
FROM teacher_material m
JOIN course c ON m.course_id = c.course_id
WHERE m.status = 'active'
GROUP BY c.course_id, c.name, m.file_type;

-- ------------------------------------------------------------
-- 15. v_student_credits: 学分缓存对账视图
--     cached_total     = student.total_credits（冗余缓存）
--     recomputed_total = 从 enrollment + course 实时聚合
--     两者应当永远相等; 不等就说明某条选课/退课事务漏了缓存维护。
-- ------------------------------------------------------------
CREATE OR REPLACE VIEW v_student_credits AS
SELECT s.username,
       a.real_name,
       s.total_credits AS cached_total,
       COALESCE(SUM(CASE WHEN c.status = 'active'
                         THEN c.credits END), 0) AS recomputed_total
FROM student s
JOIN account a ON a.username = s.username
LEFT JOIN enrollment e ON e.student_id = s.username
LEFT JOIN course c ON c.course_id = e.course_id
GROUP BY s.username, a.real_name, s.total_credits;

-- ============================================================
-- 索引设计说明 (报告里要写为什么)
-- ============================================================
-- idx_enrollment_student:  "我选了哪些课" 高频查询
-- idx_enrollment_course:   "某课选了多少人" 高频聚合
-- idx_enroll_log_student_time: 学生"选课履历"按时间倒序列出 (student_id + action_at)
-- idx_enroll_log_course:   教师按课程查看选退记录
-- idx_tmaterial_course:    "某课程有哪些公共课件" 列表
-- idx_tmaterial_uploader:  教师管理自己上传的资料
-- idx_smaterial_course:    "我在该课程上传了哪些私有资料"
-- idx_smaterial_uploader:  学生管理自己的私有资料
-- idx_snote_student_course: 学生按课程查自己的笔记
-- idx_tnote_teacher_course: 教师按课程查自己的备课笔记
-- idx_chunk_course_owner:  RAG 权限过滤: course_id IN (...) AND visibility=...
-- idx_chunk_source:        来源变更时按 (source_type, source_id) 定位待清理 chunk
-- idx_term:                倒排表按词项定位候选 chunk (混合检索的关键词分支)
