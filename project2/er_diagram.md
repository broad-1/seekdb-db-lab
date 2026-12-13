# 题目二 ER 图与关系模式

## Mermaid ER 图 (可在 Markdown 预览中直接渲染)

```mermaid
erDiagram
    account ||--|| student : "1:1 子类(学号)"
    account ||--|| teacher : "1:1 子类(工号)"
    teacher ||--o{ course : "teacher_id 授课"
    student ||--o{ enrollment : "student_id 选课"
    course  ||--o{ enrollment : "被选"
    student ||--o{ enroll_log : "选退履历"
    teacher ||--o{ teacher_material : "uploader_id 上传公共资料"
    course  ||--o{ teacher_material : "包含"
    student ||--o{ student_material : "uploader_id 上传私有资料"
    course  ||--o{ student_material : "归属"
    student ||--o{ student_note : "student_id 撰写"
    teacher ||--o{ teacher_note : "teacher_id 撰写备课笔记"
    course  ||--o{ student_note : "关联"
    course  ||--o{ teacher_note : "关联"
    teacher_material ||--o{ doc_chunk : "source_type=teacher_material"
    student_material ||--o{ doc_chunk : "source_type=student_material"
    student_note     ||--o{ doc_chunk : "source_type=student_note"
    teacher_note     ||--o{ doc_chunk : "source_type=teacher_note"
    doc_chunk ||--o{ chunk_term : "倒排词项(级联删除)"
    account   ||--o{ qa_log : "asker_id 提问(师生皆可)"
    qa_log    ||--o{ qa_citation : "被引用"

    account {
        varchar username      PK "学号/工号"
        varchar password_hash NOT NULL
        varchar role          NOT NULL CHECK(teacher|student)
        varchar real_name     NOT NULL
        varchar email
        datetime created_at
    }

    student {
        varchar username      PK FK→account
        varchar major
        varchar grade
        decimal total_credits NOT NULL DEFAULT 0 "累计学分缓存"
        datetime created_at
    }

    teacher {
        varchar username   PK FK→account
        varchar title
        varchar department
        datetime created_at
    }

    course {
        int     course_id  PK AUTO_INCREMENT
        varchar name       NOT NULL
        varchar teacher_id FK→teacher NOT NULL
        int     capacity   NOT NULL DEFAULT 30 CHECK(>0)
        decimal credits    NOT NULL
        varchar semester   NOT NULL
        varchar status     NOT NULL CHECK(active|closed|cancelled)
        datetime created_at
    }

    enrollment {
        int     enrollment_id PK AUTO_INCREMENT
        varchar student_id    FK→student NOT NULL
        int     course_id     FK→course NOT NULL
        varchar status        NOT NULL DEFAULT active CHECK(active|dropped)
        datetime enrolled_at
        datetime dropped_at
        unique  student_id_course_id UNIQUE(student_id, course_id)
    }

    enroll_log {
        int     log_id      PK AUTO_INCREMENT
        varchar student_id  FK→student NOT NULL
        int     course_id   FK→course NOT NULL
        varchar action      NOT NULL CHECK(enroll|drop)
        datetime action_at  NOT NULL
        varchar course_name NOT NULL "课程名快照"
        decimal credits     NOT NULL "学分快照"
        varchar semester    NOT NULL "学期快照"
        varchar remark
    }

    teacher_material {
        int     material_id PK AUTO_INCREMENT
        int     course_id   FK→course NOT NULL
        varchar uploader_id FK→teacher NOT NULL
        varchar title       NOT NULL
        text    description
        varchar file_path   NOT NULL
        varchar file_type   NOT NULL
        int     file_size   NOT NULL CHECK(>=0 AND <=50MB)
        varchar status      NOT NULL DEFAULT active CHECK(active|deleted)
        datetime deleted_at
        datetime created_at
        datetime updated_at
    }

    student_material {
        int     material_id PK AUTO_INCREMENT
        int     course_id   FK→course NOT NULL
        varchar uploader_id FK→student NOT NULL
        varchar title       NOT NULL
        text    description
        varchar file_path   NOT NULL
        varchar file_type   NOT NULL
        int     file_size   NOT NULL CHECK(>=0 AND <=50MB)
        varchar status      NOT NULL DEFAULT active CHECK(active|deleted)
        datetime deleted_at
        datetime created_at
        datetime updated_at
    }

    student_note {
        int     note_id    PK AUTO_INCREMENT
        varchar student_id FK→student NOT NULL
        int     course_id  FK→course NOT NULL
        varchar title      NOT NULL
        text    content    NOT NULL
        datetime created_at
        datetime updated_at
    }

    teacher_note {
        int     note_id    PK AUTO_INCREMENT
        varchar teacher_id FK→teacher NOT NULL
        int     course_id  FK→course NOT NULL
        varchar title      NOT NULL
        text    content    NOT NULL
        datetime created_at
        datetime updated_at
    }

    doc_chunk {
        int     chunk_id    PK AUTO_INCREMENT
        varchar source_type NOT NULL CHECK(teacher_material|student_material|student_note|teacher_note)
        int     source_id   NOT NULL
        varchar owner_id    NOT NULL
        int     course_id   NOT NULL
        varchar visibility  NOT NULL CHECK(course|private)
        int     chunk_index NOT NULL
        text    content     NOT NULL
        vector  embedding   NOT NULL VECTOR(384)
        datetime created_at
        unique  source_type_id_idx UNIQUE(source_type, source_id, chunk_index)
        index   idx_course_owner   INDEX(course_id, owner_id, visibility)
        index   idx_source         INDEX(source_type, source_id)
    }

    chunk_term {
        int     chunk_id PK FK→doc_chunk NOT NULL
        varchar term     PK NOT NULL
        int     tf       NOT NULL
        index   idx_term INDEX(term)
    }

    qa_log {
        int     qa_id    PK AUTO_INCREMENT
        varchar asker_id FK→account NOT NULL
        text    question NOT NULL
        text    answer   NOT NULL
        datetime created_at
    }

    qa_citation {
        int     qa_id        PK FK→qa_log
        varchar source_type  PK NOT NULL CHECK(四类来源)
        int     source_id    PK NOT NULL
        int     chunk_index  PK NOT NULL
        int     chunk_id     "软关联 doc_chunk, 可空"
        varchar content_snippet "引用片段快照"
    }
```

## 超类 / 子类映射说明

`account` 是超类，只放**登录与公共属性**（账号、密码散列、角色、姓名、邮箱）；
`student` / `teacher` 是一对一子类，用**同主键**（学号 / 工号）指向 `account`，存放角色专有属性。

为什么这样切，而不是两张完全独立的表：

| 关注点 | 超类+子类 | 两张独立表 |
|---|---|---|
| 登录 | 查 `account` 一张表即可 | 先查学生表，查不到再查教师表 |
| 学号/工号唯一性 | 由 `account` 主键天然保证 | 数据库无法跨表约束，只能靠格式 CHECK 或触发器 |
| 公共字段 | 只存一份 | real_name/email 等重复两份 |
| 学生专有属性 | 落在 `student`（如 `total_credits`、`major`） | 落在学生表 |
| 教师专有属性 | 落在 `teacher`（如 `title`、`department`） | 落在教师表 |

`qa_log.asker_id` 指向超类 `account`，因为**教师和学生都会提问**；如果把提问人指向某个子类，
就会出现"一半提问者的外键无法约束"的问题。

## 两类关系

### 业务关系
- 教师 —— 1:N —— 课程（course.teacher_id → teacher.username）
- 学生 —— 1:N —— 选课记录（enrollment.student_id → student.username）
- 课程 —— 1:N —— 选课记录（enrollment.course_id）
- 学生 —— 1:N —— 选退履历（enroll_log.student_id）
- 课程 —— 1:N —— 教师公共资料（teacher_material.course_id）
- 教师 —— 1:N —— 教师公共资料（teacher_material.uploader_id）
- 课程 —— 1:N —— 学生私有资料（student_material.course_id）
- 学生 —— 1:N —— 学生私有资料（student_material.uploader_id）
- 学生 —— 1:N —— 学生笔记（student_note.student_id）
- 教师 —— 1:N —— 教师备课笔记（teacher_note.teacher_id）

### 权属关系（RAG 权限过滤落点）
- `teacher_material` → 恒为公共：visibility = `course`，owner = uploader_id
- `student_material` → 恒为私有：visibility = `private`，owner = uploader_id
- `student_note` → 恒为私有：owner = student_id
- `teacher_note` → 恒为私有：owner = teacher_id
- `doc_chunk` 同时携带 `source_type + owner_id + course_id + visibility`
  → 权限判断与向量排序能写进同一条 SQL：`WHERE (course_id IN (...) AND visibility='course') OR (owner_id=我 AND visibility='private')`

把"资料/笔记拆成学生版与教师版"的直接好处：`visibility` 不再是一个可空、可写错的状态列，
而是**由所在表决定**——教师资料表里不可能出现私有记录，学生资料表里也不可能出现公共记录，
非法组合在结构上就不存在了。

## 关系模式

### 函数依赖与范式
- `account.username → password_hash, role, real_name, email, created_at`（BCNF）
- `student.username → major, grade, total_credits, created_at`（BCNF；主键继承自 account）
- `teacher.username → title, department, created_at`（BCNF）
- `course.course_id → name, teacher_id, capacity, credits, semester, status`（BCNF）
- `enrollment.enrollment_id → student_id, course_id, status, enrolled_at, dropped_at`
  同时 `(student_id, course_id) → enrollment_id, status`（UNIQUE 等价候选键，BCNF）
- `enroll_log.log_id → student_id, course_id, action, action_at, course_name, credits, semester`（BCNF；
  `course_name/credits/semester` 是**刻意的历史快照**，不依赖 course_id 的当前值）
- `teacher_material.material_id → course_id, uploader_id, title, description, file_path, file_type, file_size, status`（BCNF）
- `student_material.material_id → course_id, uploader_id, title, description, file_path, file_type, file_size, status`（BCNF）
- `student_note.note_id → student_id, course_id, title, content`（BCNF）
- `teacher_note.note_id → teacher_id, course_id, title, content`（BCNF）
- `doc_chunk.chunk_id → source_type, source_id, owner_id, course_id, visibility, chunk_index, content, embedding`
  同时 `(source_type, source_id, chunk_index) → chunk_id`（BCNF）
- `chunk_term(chunk_id, term) → tf`（BCNF；复合主键，随 doc_chunk 级联删除）
- `qa_log.qa_id → asker_id, question, answer`（BCNF）
- `qa_citation(qa_id, source_type, source_id, chunk_index) → content_snippet`（BCNF）

**结论：所有基表均满足 BCNF。**

### 关于 `student.total_credits` 的范式说明

`total_credits` 不是原始事实，而是 `SELECT SUM(course.credits) FROM enrollment JOIN course` 的**派生值**。
严格按范式它不该出现在 `student` 里（存在传递依赖）。这里做了**有意的反规范化**：

- 收益：首页和"我的"页面直接读一列，不用每次聚合；
- 代价：选课、退课、课程学分变更三个写路径必须同步维护，且与业务写入放在**同一事务**内；
- 兜底：视图 `v_student_credits` 把缓存值与实时聚合值并排输出，`cached_total <> recomputed_total` 即为漏维护，
  校验查询恒返回 0 行。

这与 `doc_chunk` 的冗余字段是同一类权衡：**读远多于写时，用空间和写入复杂度换读取路径的简洁**。

## 索引设计

| 索引 | 字段 | 理由 |
|---|---|---|
| idx_enrollment_student | enrollment(student_id) | "我选了哪些课" 高频查询 |
| idx_enrollment_course  | enrollment(course_id)  | "某课已选人数" 高频聚合 + 容量统计 |
| idx_enroll_log_student_time | enroll_log(student_id, action_at) | 学生选退履历按时间倒序 |
| idx_enroll_log_course  | enroll_log(course_id) | 教师按课程审计选退波动 |
| idx_tmaterial_course   | teacher_material(course_id, status) | 按课程列出活跃公共资料 |
| idx_tmaterial_uploader | teacher_material(uploader_id) | 教师管理自己上传的资料 |
| idx_smaterial_course   | student_material(course_id, status) | 按课程列出我的私有资料 |
| idx_smaterial_uploader | student_material(uploader_id) | 学生管理自己的私有资料 |
| idx_snote_student_course | student_note(student_id, course_id) | 学生按课程查笔记 |
| idx_tnote_teacher_course | teacher_note(teacher_id, course_id) | 教师按课程查备课笔记 |
| idx_chunk_course_owner | doc_chunk(course_id, owner_id, visibility) | **RAG 权限过滤核心索引**，三元组定位可检索集合 |
| idx_chunk_source       | doc_chunk(source_type, source_id) | 资料/笔记变更时，定位待失效 chunk |
| idx_term               | chunk_term(term) | 混合检索的关键词分支：按词项定位候选 chunk |

## 视图

| 视图 | 作用 |
|---|---|
| v_course_stats | 课程容量 / 已选 / 剩余名额 |
| v_material_stats | 教师资料按课程 + 类型统计 |
| v_student_credits | 学分缓存对账：cached_total vs recomputed_total |
