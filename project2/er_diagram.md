# 题目二 ER 图与关系模式

## Mermaid ER 图 (可在 Markdown 预览中直接渲染)

```mermaid
erDiagram
    user ||--o{ course : "teacher_id 授课"
    user ||--o{ enrollment : "student_id 选课"
    course ||--o{ enrollment : "被选"
    course ||--o{ material : "包含"
    user ||--o{ material : "uploader_id 上传"
    course ||--o{ note : "关联"
    user ||--o{ note : "student_id 撰写"
    material ||--o{ doc_chunk : "source_type=material"
    note     ||--o{ doc_chunk : "source_type=note"
    doc_chunk||--o{ chunk_term : "倒排词项 (级联删除)"
    user     ||--o{ qa_log : "asker_id 提问"
    qa_log   ||--o{ qa_citation : "被引用"
    doc_chunk||--o{ qa_citation : "引用出处 (chunk_id 软关联, 可空)"

    user {
        int    user_id         PK AUTO_INCREMENT
        varchar username       UK NOT NULL
        varchar password_hash  NOT NULL
        varchar role           NOT NULL CHECK(teacher|student)
        varchar real_name      NOT NULL
        varchar email
        datetime created_at
    }

    course {
        int    course_id       PK AUTO_INCREMENT
        varchar name           NOT NULL
        int    teacher_id      FK→user NOT NULL
        int    capacity        NOT NULL DEFAULT 30 CHECK(>0)
        decimal credits        NOT NULL
        varchar semester       NOT NULL
        varchar status         NOT NULL CHECK(active|closed|cancelled)
        datetime created_at
    }

    enrollment {
        int    enrollment_id    PK AUTO_INCREMENT
        int    student_id      FK→user NOT NULL
        int    course_id       FK→course NOT NULL
        varchar status         NOT NULL DEFAULT active CHECK(active|dropped)
        datetime enrolled_at
        datetime dropped_at
        unique student_id_course_id UNIQUE(student_id, course_id)
    }

    material {
        int    material_id     PK AUTO_INCREMENT
        int    course_id       FK→course NOT NULL
        int    uploader_id     FK→user NOT NULL
        varchar title          NOT NULL
        varchar description    TEXT
        varchar file_path      NOT NULL
        varchar file_type      NOT NULL
        int    file_size       NOT NULL CHECK(size>=0 AND <=50MB)
        varchar visibility     NOT NULL DEFAULT course CHECK(course|private)
        varchar status         NOT NULL DEFAULT active CHECK(active|deleted)
        datetime deleted_at
        datetime created_at
        datetime updated_at
    }

    note {
        int    note_id         PK AUTO_INCREMENT
        int    student_id      FK→user NOT NULL
        int    course_id       FK→course NOT NULL
        varchar title          NOT NULL
        text   content         NOT NULL
        datetime created_at
        datetime updated_at
    }

    doc_chunk {
        int    chunk_id        PK AUTO_INCREMENT
        varchar source_type    NOT NULL CHECK(material|note)
        int    source_id       NOT NULL
        int    owner_id        NOT NULL
        int    course_id       NOT NULL
        varchar visibility     NOT NULL CHECK(course|private)
        int    chunk_index     NOT NULL
        text   content         NOT NULL
        vector embedding       NOT NULL VECTOR(384)
        datetime created_at
        unique source_type_id_idx UNIQUE(source_type, source_id, chunk_index)
        index  idx_course_owner  INDEX(course_id, owner_id, visibility)
        index  idx_source         INDEX(source_type, source_id)
    }

    qa_log {
        int    qa_id           PK AUTO_INCREMENT
        int    asker_id        FK→user NOT NULL
        text   question        NOT NULL
        text   answer          NOT NULL
        datetime created_at
    }

    chunk_term {
        int    chunk_id        PK FK→doc_chunk NOT NULL
        varchar term           PK NOT NULL
        int    tf              NOT NULL
        index  idx_term        INDEX(term)
    }

    qa_citation {
        int     qa_id           PK FK→qa_log
        varchar source_type     PK NOT NULL CHECK(material|note)
        int     source_id       PK NOT NULL
        int     chunk_index     PK NOT NULL
        int     chunk_id        "软关联 doc_chunk, 可空"
        varchar content_snippet "引用片段快照"
    }
```

## 两类关系

### 业务关系
- 教师 —— 1:N —— 课程（teacher_id）
- 课程 —— 1:N —— 选课记录（enrollment.course_id）
- 学生 —— 1:N —— 选课记录（enrollment.student_id）
- 课程 —— 1:N —— 教学资料（material.course_id）
- 课程 —— 1:N —— 个人笔记（note.course_id）
- 学生 —— 1:N —— 个人笔记（note.student_id）

### 权属关系（RAG 权限过滤落点）
- material.owner = uploader_id, visibility = course → 只有选课学生可见
- note.owner = student_id, visibility 隐含为 private → 仅本人可见
- doc_chunk 同时携带 course_id + owner_id + visibility + source_type
  → RAG 可直接 `WHERE course_id IN (...) AND visibility='course' OR owner_id=我自己` 下推

## 关系模式

### 函数依赖与范式
- user.user_id → username, password_hash, role, real_name, email （BCNF, 主键唯一）
- course.course_id → name, teacher_id, capacity, credits, semester, status （BCNF）
- enrollment.enrollment_id → student_id, course_id, status, enrolled_at, dropped_at
  同时 (student_id, course_id) → enrollment_id, status （BCNF, UNIQUE 约束等价候选键）
- material.material_id → course_id, uploader_id, title, description, file_path, file_type, file_size, visibility, status （BCNF）
- note.note_id → student_id, course_id, title, content （BCNF）
- doc_chunk.chunk_id → source_type, source_id, owner_id, course_id, visibility, chunk_index, content, embedding
  同时 (source_type, source_id, chunk_index) → chunk_id （BCNF）
- chunk_term(chunk_id, term) → tf （BCNF, 复合主键；随 doc_chunk 级联删除）
- qa_log.qa_id → asker_id, question, answer （BCNF）

**结论：所有表均满足 BCNF**，无主属性传递依赖、无部分依赖。

## 索引设计

| 索引 | 字段 | 理由 |
|---|---|---|
| idx_enrollment_student | enrollment(student_id) | "我选了哪些课" 高频查询 |
| idx_enrollment_course  | enrollment(course_id)  | "某课已选人数" 高频聚合 + 容量统计 |
| idx_material_course    | material(course_id, status) | 按课程列出活跃资料 |
| idx_material_uploader  | material(uploader_id)  | 教师管理自己上传的资料 |
| idx_note_student_course | note(student_id, course_id) | 学生按课程查笔记 |
| idx_chunk_course_owner | doc_chunk(course_id, owner_id, visibility) | **RAG 权限过滤核心索引**，三元组定位可检索集合 |
| idx_chunk_source       | doc_chunk(source_type, source_id) | 资料/笔记变更时，定位待失效 chunk |
| idx_term               | chunk_term(term) | 混合检索的关键词分支：按词项定位候选 chunk |

