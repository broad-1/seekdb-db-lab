# 题目二 ER 图与关系模式

> 完整单图版（12 实体 / 21 联系 / 80 属性，Chen 表示法，可直接讲解）：[`../完整ER图.html`](../完整ER图.html)
> 原始矢量图 [`../完整ER图.svg`](../完整ER图.svg)、位图 [`../完整ER图.png`](../完整ER图.png)。

> 本文分两层，讲解顺序**先文字、后图形**：
> - **一、Chen 表示法 ER 图**：课程验收要求的**概念模型**（矩形实体、菱形联系、椭圆属性、主键下划线、联系标注基数）；
> - **二、实现层表结构关系图**：Mermaid `erDiagram`，与 `schema.sql` 逐表一一对应，用来讲主外键、约束、索引。
>
> 两层不要混讲：Chen 图里不出现字段类型、不出现外键列名，只回答「有哪些实体、实体之间是什么联系、基数是几」。

## 一、Chen 表示法 ER 图

### 1. 图例

| 记号 | 含义 | 本项目示例 |
|---|---|---|
| 矩形 | 实体 | 账户、课程、学生笔记 |
| 菱形 | 联系 | 选课、授课、上传、引用 |
| 椭圆 | 属性 | 学号、学分、状态 |
| 椭圆内下划线 | 主键属性 | <u>username</u>、<u>course_id</u> |
| 连线上的 1 / N / M | 基数（1 端、多端、多对多） | 教师 1:N 课程；学生 M:N 课程 |

> 说明：Mermaid 没有原生椭圆，属性统一用**圆角椭圆**表示，主键在椭圆内加下划线；
> 多对多联系在关系模式落地时拆成独立的表（如「选课」→ `enrollment`），这一点在第 3 张图的说明里点出来。

### 2. 实体与属性（先文字，后图形）

| 实体 | 主键 | 主要属性 | 说明 |
|---|---|---|---|
| 账户 account | <u>username</u> 学号/工号 | password_hash、role、real_name、department、email | 登录超类，师生共用一张表，学号/工号唯一性由主键保证；学院为师生共有属性 |
| 学生 student | <u>username</u>（同为外键） | major、grade、total_credits | 账户的子类，1:1 同主键；total_credits 是累计学分缓存 |
| 教师 teacher | <u>username</u>（同为外键） | title | 账户的子类，1:1 同主键；院系已在超类 |
| 课程 course | <u>course_id</u> | name、capacity、credits、semester、open_department、status | 教师开课；capacity>0 由 CHECK 约束；open_department 为空表示全校开放 |
| 选退履历 enroll_log | <u>log_id</u> | action、action_at、course_name、credits、semester | 追加式审计表，快照课程名/学分/学期 |
| 教师资料 teacher_material | <u>material_id</u> | title、file_type、file_size、status | 恒为课程公开资料 |
| 学生资料 student_material | <u>material_id</u> | title、file_type、file_size、status | 恒为私有，仅上传者可见 |
| 学生笔记 student_note | <u>note_id</u> | title、content | 恒为私有，仅本人可见 |
| 教师笔记 teacher_note | <u>note_id</u> | title、content | 教师备课笔记，恒为私有 |
| 知识片段 doc_chunk | <u>chunk_id</u> | source_type、source_id、owner_id、course_id、visibility、chunk_index、content、embedding | 检索地基：向量 + 权限字段同表 |
| 倒排词项 chunk_term | <u>chunk_id</u> + <u>term</u>（复合） | tf | 关键词检索的词法索引 |
| 问答记录 qa_log | <u>qa_id</u> | question、answer、created_at | 师生都可提问 |
| 引用快照 qa_citation | <u>qa_id</u> + <u>source_type</u> + <u>source_id</u> + <u>chunk_index</u> | chunk_id（软关联）、content_snippet | 引用溯源快照，不随索引重建丢失 |

### 3. 联系与基数（先文字，后图形）

| 联系 | 参与实体 | 基数 | 落地位置 |
|---|---|---|---|
| 继承 | 账户 — 学生 | 1 : 1 | student.username 同主键指向 account |
| 继承 | 账户 — 教师 | 1 : 1 | teacher.username 同主键指向 account |
| 授课 | 教师 — 课程 | 1 : N | course.teacher_id |
| 选课 | 学生 — 课程 | M : N | 落地为 `enrollment` 表：enrolled_at，且 UNIQUE(student_id, course_id)；退课为物理删除 |
| 记录 | 学生 — 选退履历 | 1 : N | enroll_log.student_id |
| 对应 | 课程 — 选退履历 | 1 : N | enroll_log.course_id |
| 上传 | 教师 — 教师资料 | 1 : N | teacher_material.uploader_id |
| 归属 | 课程 — 教师资料 | 1 : N | teacher_material.course_id |
| 上传 | 学生 — 学生资料 | 1 : N | student_material.uploader_id |
| 归属 | 课程 — 学生资料 | 1 : N | student_material.course_id |
| 撰写 | 学生 — 学生笔记 | 1 : N | student_note.student_id |
| 关联 | 课程 — 学生笔记 | 1 : N | student_note.course_id |
| 撰写 | 教师 — 教师笔记 | 1 : N | teacher_note.teacher_id |
| 关联 | 课程 — 教师笔记 | 1 : N | teacher_note.course_id |
| 切分 | 四类资料/笔记 — 知识片段 | 1 : N | doc_chunk(source_type, source_id) |
| 提问 | 账户 — 问答记录 | 1 : N | qa_log.asker_id |
| 引用 | 问答记录 — 知识片段 | M : N | 落地为 `qa_citation` 快照（含片段序号与摘要） |

### 4. 图 1：账户 / 学生 / 教师（超类—子类）

账户是超类，学生、教师各自与账户构成 1:1 的「继承」联系，主键同名（学号 / 工号）。

```mermaid
flowchart TB
  classDef ent fill:#fdf6e3,stroke:#8c6d3f,stroke-width:2px,color:#2b2118
  classDef rel fill:#e8f1e4,stroke:#4b6b46,stroke-width:2px,color:#22301f
  classDef attr fill:#ffffff,stroke:#b9a48a,stroke-width:1px,color:#3a3128

  ACC[账户 account]:::ent
  STU[学生 student]:::ent
  TEA[教师 teacher]:::ent
  R1{继承}:::rel
  R2{继承}:::rel

  ACC ---|1| R1 ---|1| STU
  ACC ---|1| R2 ---|1| TEA

  A1([<u>username</u>]):::attr
  A2([password_hash]):::attr
  A3([role]):::attr
  A4([real_name]):::attr
  A5([email]):::attr
  A6([department]):::attr
  ACC --- A1
  ACC --- A2
  ACC --- A3
  ACC --- A4
  ACC --- A5
  ACC --- A6

  S1([<u>username</u>]):::attr
  S2([major]):::attr
  S3([grade]):::attr
  S4([total_credits]):::attr
  STU --- S1
  STU --- S2
  STU --- S3
  STU --- S4

  T1([<u>username</u>]):::attr
  T2([title]):::attr
  TEA --- T1
  TEA --- T2
```

### 5. 图 2：课程、选课与选退履历

「选课」在学生与课程之间是 **M:N** 的菱形联系；关系模式落地时拆成 `enrollment` 表，
联系自身的属性（选课时间）随表一起落地。退选履历是独立实体，按时间留痕。

> 本图只展开「课程」和「选退履历」的属性；学生、教师的属性已在图 1 给出，这里保留实体框、不再重复画椭圆，避免一张图过密。

```mermaid
flowchart TB
  classDef ent fill:#fdf6e3,stroke:#8c6d3f,stroke-width:2px,color:#2b2118
  classDef rel fill:#e8f1e4,stroke:#4b6b46,stroke-width:2px,color:#22301f
  classDef attr fill:#ffffff,stroke:#b9a48a,stroke-width:1px,color:#3a3128

  STU[学生]:::ent
  TEA[教师]:::ent
  CRS[课程 course]:::ent
  LOG[选退履历 enroll_log]:::ent
  R_T{授课}:::rel
  R_P{选课}:::rel
  R_L1{记录}:::rel
  R_L2{对应}:::rel

  TEA ---|1| R_T ---|N| CRS
  STU ---|M| R_P ---|N| CRS
  STU ---|1| R_L1 ---|N| LOG
  CRS ---|1| R_L2 ---|N| LOG

  C1([<u>course_id</u>]):::attr
  C2([name]):::attr
  C3([credits]):::attr
  C4([capacity]):::attr
  C5([semester]):::attr
  C6([status 进行中/停开/取消]):::attr
  CRS --- C1
  CRS --- C2
  CRS --- C3
  CRS --- C4
  CRS --- C5
  CRS --- C6

  P1([enrolled_at]):::attr
  R_P --- P1

  L1([<u>log_id</u>]):::attr
  L2([action 选/退]):::attr
  L3([action_at]):::attr
  L4([course_name 快照]):::attr
  L5([credits 快照]):::attr
  LOG --- L1
  LOG --- L2
  LOG --- L3
  LOG --- L4
  LOG --- L5
```

### 6. 图 3：资料与笔记（可见性由「在哪种表里」决定）

教师资料、学生资料、学生笔记、教师笔记是**四个独立实体**，不再共用一个 `visibility` 属性：
教师资料恒为课程公开，其余三类恒为私有。这比「一列可空状态位」更难写错。
四类来源切分成知识片段的「切分」联系放在图 4，本图只画归属与撰写。

```mermaid
flowchart TB
  classDef ent fill:#fdf6e3,stroke:#8c6d3f,stroke-width:2px,color:#2b2118
  classDef rel fill:#e8f1e4,stroke:#4b6b46,stroke-width:2px,color:#22301f
  classDef attr fill:#ffffff,stroke:#b9a48a,stroke-width:1px,color:#3a3128

  CRS[课程]:::ent
  TEA[教师]:::ent
  STU[学生]:::ent
  TM[教师资料]:::ent
  SM[学生资料]:::ent
  SN[学生笔记]:::ent
  TN[教师笔记]:::ent

  R1{上传}:::rel
  R2{归属}:::rel
  R3{上传}:::rel
  R4{归属}:::rel
  R5{撰写}:::rel
  R6{关联}:::rel
  R7{撰写}:::rel
  R8{关联}:::rel

  TEA ---|1| R1 ---|N| TM
  CRS ---|1| R2 ---|N| TM
  STU ---|1| R3 ---|N| SM
  CRS ---|1| R4 ---|N| SM
  STU ---|1| R5 ---|N| SN
  CRS ---|1| R6 ---|N| SN
  TEA ---|1| R7 ---|N| TN
  CRS ---|1| R8 ---|N| TN

  M1([<u>material_id</u>]):::attr
  M2([title]):::attr
  M3([status 有效/已删]):::attr
  TM --- M1
  TM --- M2
  TM --- M3

  N1([<u>note_id</u>]):::attr
  N2([title]):::attr
  N3([content]):::attr
  SN --- N1
  SN --- N2
  SN --- N3

  X1([<u>material_id</u>]):::attr
  X2([title]):::attr
  X3([status 有效/已删]):::attr
  SM --- X1
  SM --- X2
  SM --- X3

  Y1([<u>note_id</u>]):::attr
  Y2([title]):::attr
  Y3([content]):::attr
  TN --- Y1
  TN --- Y2
  TN --- Y3
```

### 7. 图 4：知识片段与问答引用（RAG 的落点）

四类资料/笔记「切分」成知识片段（1:N）；问答记录与知识片段之间是 M:N 的「引用」联系，
关系模式里落地为带快照属性的 `qa_citation`，这样重建索引也不会丢历史引用。

> 概念上四类资料/笔记同属「资料、笔记」一族，这里合并成一个抽象实体，实现层对应四张表（见图 3 与第二节）；
> 账户的属性已在图 1 给出，此处只保留实体框；倒排词项 `chunk_term` 是检索辅助结构，只在实现层出现。

```mermaid
flowchart TB
  classDef ent fill:#fdf6e3,stroke:#8c6d3f,stroke-width:2px,color:#2b2118
  classDef rel fill:#e8f1e4,stroke:#4b6b46,stroke-width:2px,color:#22301f
  classDef attr fill:#ffffff,stroke:#b9a48a,stroke-width:1px,color:#3a3128

  SRC[资料 / 笔记（四类）]:::ent
  CH[知识片段 doc_chunk]:::ent
  QA[问答记录 qa_log]:::ent
  ACC[账户]:::ent
  R_C1{切分}:::rel
  R_C2{引用}:::rel
  R_C3{提问}:::rel

  SRC ---|1| R_C1 ---|N| CH
  QA ---|M| R_C2 ---|N| CH
  ACC ---|1| R_C3 ---|N| QA

  K1([<u>chunk_id</u>]):::attr
  K2([source_type 四类来源]):::attr
  K3([visibility 公开/私有]):::attr
  K4([embedding VECTOR 384]):::attr
  CH --- K1
  CH --- K2
  CH --- K3
  CH --- K4

  Q1([<u>qa_id</u>]):::attr
  Q2([question]):::attr
  Q3([answer]):::attr
  QA --- Q1
  QA --- Q2
  QA --- Q3

  U1([<u>source_type</u>]):::attr
  U2([<u>source_id</u>]):::attr
  U3([<u>chunk_index</u>]):::attr
  U4([content_snippet 快照]):::attr
  R_C2 --- U1
  R_C2 --- U2
  R_C2 --- U3
  R_C2 --- U4
```

## 二、实现层表结构关系图（Mermaid erDiagram）

> 上一层回答「是什么关系」，这一层回答「关系落在哪些列、约束、索引上」，与 `schema.sql` 逐表对应。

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
        varchar username PK "学号/工号"
        varchar password_hash "NOT NULL"
        varchar role "NOT NULL CHECK(teacher|student)"
        varchar real_name "NOT NULL"
        varchar department "学院(师生共有)"
        varchar email
        datetime created_at
    }

    student {
        varchar username PK, FK "→account"
        varchar major
        varchar grade
        decimal total_credits "NOT NULL DEFAULT 0 累计学分缓存"
        datetime created_at
    }

    teacher {
        varchar username PK, FK "→account"
        varchar title
        datetime created_at
    }

    course {
        int     course_id PK "AUTO_INCREMENT"
        varchar name "NOT NULL"
        varchar teacher_id FK "→teacher NOT NULL"
        int     capacity "NOT NULL DEFAULT 30 CHECK(>0)"
        decimal credits "NOT NULL"
        varchar semester "NOT NULL"
        varchar open_department "空=全校开放"
        varchar status "NOT NULL CHECK(active|closed|cancelled)"
        datetime created_at
    }

    enrollment {
        int     enrollment_id PK "AUTO_INCREMENT"
        varchar student_id FK "→student NOT NULL"
        int     course_id FK "→course NOT NULL"
        datetime enrolled_at
        unique  student_id_course_id "UNIQUE(student_id, course_id)"
    }

    enroll_log {
        int     log_id PK "AUTO_INCREMENT"
        varchar student_id FK "→student NOT NULL"
        int     course_id FK "→course NOT NULL"
        varchar action "NOT NULL CHECK(enroll|drop)"
        datetime action_at "NOT NULL"
        varchar course_name "NOT NULL 课程名快照"
        decimal credits "NOT NULL 学分快照"
        varchar semester "NOT NULL 学期快照"
        varchar remark
    }

    teacher_material {
        int     material_id PK "AUTO_INCREMENT"
        int     course_id FK "→course NOT NULL"
        varchar uploader_id FK "→teacher NOT NULL"
        varchar title "NOT NULL"
        text    description
        varchar file_path "NOT NULL"
        varchar file_type "NOT NULL"
        int     file_size "NOT NULL CHECK(>=0 AND <=50MB)"
        varchar status "NOT NULL DEFAULT active CHECK(active|deleted)"
        datetime deleted_at
        datetime created_at
        datetime updated_at
    }

    student_material {
        int     material_id PK "AUTO_INCREMENT"
        int     course_id FK "→course NOT NULL"
        varchar uploader_id FK "→student NOT NULL"
        varchar title "NOT NULL"
        text    description
        varchar file_path "NOT NULL"
        varchar file_type "NOT NULL"
        int     file_size "NOT NULL CHECK(>=0 AND <=50MB)"
        varchar status "NOT NULL DEFAULT active CHECK(active|deleted)"
        datetime deleted_at
        datetime created_at
        datetime updated_at
    }

    student_note {
        int     note_id PK "AUTO_INCREMENT"
        varchar student_id FK "→student NOT NULL"
        int     course_id FK "→course NOT NULL"
        varchar title "NOT NULL"
        text    content "NOT NULL"
        datetime created_at
        datetime updated_at
    }

    teacher_note {
        int     note_id PK "AUTO_INCREMENT"
        varchar teacher_id FK "→teacher NOT NULL"
        int     course_id FK "→course NOT NULL"
        varchar title "NOT NULL"
        text    content "NOT NULL"
        datetime created_at
        datetime updated_at
    }

    doc_chunk {
        int     chunk_id PK "AUTO_INCREMENT"
        varchar source_type "NOT NULL CHECK(teacher_material|student_material|student_note|teacher_note)"
        int     source_id "NOT NULL"
        varchar owner_id "NOT NULL"
        int     course_id "NOT NULL"
        varchar visibility "NOT NULL CHECK(course|private)"
        int     chunk_index "NOT NULL"
        text    content "NOT NULL"
        vector  embedding "NOT NULL VECTOR(384)"
        datetime created_at
        unique  source_type_id_idx "UNIQUE(source_type, source_id, chunk_index)"
        index   idx_course_owner "INDEX(course_id, owner_id, visibility)"
        index   idx_source "INDEX(source_type, source_id)"
    }

    chunk_term {
        int     chunk_id PK, FK "→doc_chunk NOT NULL"
        varchar term PK "NOT NULL"
        int     tf "NOT NULL"
        index   idx_term "INDEX(term)"
    }

    qa_log {
        int     qa_id PK "AUTO_INCREMENT"
        varchar asker_id FK "→account NOT NULL"
        text    question "NOT NULL"
        text    answer "NOT NULL"
        datetime created_at
    }

    qa_citation {
        int     qa_id PK, FK "→qa_log"
        varchar source_type PK "NOT NULL CHECK(四类来源)"
        int     source_id PK "NOT NULL"
        int     chunk_index PK "NOT NULL"
        int     chunk_id "软关联 doc_chunk, 可空"
        varchar content_snippet "引用片段快照"
    }
```

## 三、超类 / 子类映射说明

`account` 是超类，只放**登录与公共属性**（账号、密码散列、角色、姓名、邮箱）；
`student` / `teacher` 是一对一子类，用**同主键**（学号 / 工号）指向 `account`，存放角色专有属性。

为什么这样切，而不是两张完全独立的表：

| 关注点 | 超类+子类 | 两张独立表 |
|---|---|---|
| 登录 | 查 `account` 一张表即可 | 先查学生表，查不到再查教师表 |
| 学号/工号唯一性 | 由 `account` 主键天然保证 | 数据库无法跨表约束，只能靠格式 CHECK 或触发器 |
| 公共字段 | 只存一份 | real_name/email 等重复两份 |
| 学生专有属性 | 落在 `student`（如 `total_credits`、`major`） | 落在学生表 |
| 教师专有属性 | 落在 `teacher`（如 `title`）；师生共有的学院落在 `account.department` | 落在教师表 / 超类 |

`qa_log.asker_id` 指向超类 `account`，因为**教师和学生都会提问**；如果把提问人指向某个子类，
就会出现"一半提问者的外键无法约束"的问题。

## 四、两类关系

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

## 五、关系模式

### 函数依赖与范式
- `account.username → password_hash, role, real_name, department, email, created_at`（BCNF）
- `student.username → major, grade, total_credits, created_at`（BCNF；主键继承自 account）
- `teacher.username → title, created_at`（BCNF）
- `course.course_id → name, teacher_id, capacity, credits, semester, open_department, status`（BCNF）
- `enrollment.enrollment_id → student_id, course_id, enrolled_at`
  同时 `(student_id, course_id) → enrollment_id, enrolled_at`（UNIQUE 等价候选键，BCNF）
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

## 六、索引设计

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

## 七、视图

| 视图 | 作用 |
|---|---|
| v_course_stats | 课程容量 / 已选 / 剩余名额 |
| v_material_stats | 教师资料按课程 + 类型统计 |
| v_student_credits | 学分缓存对账：cached_total vs recomputed_total |
