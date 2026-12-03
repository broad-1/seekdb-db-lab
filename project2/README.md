# 题目二 · 智能课程管理与学习知识库系统（SeekDB + RAG）

一个基于 **SeekDB 嵌入式数据库** 的课程管理 Web 系统，覆盖教师开课、学生选课（事务/容量约束）、
教学资料上传与权限控制、个人笔记，以及基于向量检索的 **课程知识库问答（RAG）**。

数据库同时承担三类职责：

| 角色 | 实现 |
|---|---|
| 业务库 | 用户 / 课程 / 选课 / 资料 / 笔记 / 问答日志，8 张表，外键 + CHECK + UNIQUE + 事务 |
| 向量库 | `doc_chunk` 表内 `VECTOR(384)` 列 + `L2_DISTANCE` 排序，权限过滤与向量检索**同一条 SQL** |
| 日志/溯源 | `qa_log` + `qa_citation`，回答可回溯到具体资料或笔记片段 |

---

## 一、运行环境

- **操作系统**：Windows + WSL2 Ubuntu（SeekDB 嵌入式 Python 绑定目前只提供 Linux 版本）
- **Python**：3.10+（实测 3.12）
- **必装依赖**：`flask`、`werkzeug`、`seekdb`、`pyseekdb`（嵌入模型）、`python-docx`、`pypdf`

```bash
# 在 WSL2 Ubuntu 中执行
python3 -m venv ~/seekdb-labs/project2/.venv
source ~/seekdb-labs/project2/.venv/bin/activate
pip install flask werkzeug "seekdb>=1.4.0" "pyseekdb==1.4.0.post1" python-docx pypdf
```

> 说明：`pyseekdb` 首次调用嵌入函数会**自动下载约 86MB 的 ONNX 模型**（BGE 小模型，输出 **384 维**），
> 之后离线可用。向量维度与 `schema.sql` 中 `VECTOR(384)` 严格一致，换模型必须同步改表。

---

## 二、启动步骤

```bash
cd /mnt/d/课件报告/大三上/数据库/实验/大实验/project2
source ~/seekdb-labs/project2/.venv/bin/activate

# 1) 初始化数据库（建库 + 建表 + 灌 seed 数据）
python init_db.py

# 2) 建立/重建向量索引（资料 + 笔记 → 切块 → 嵌入 → doc_chunk）
python rag_index.py rebuild

# 3) 启动 Web 服务
python app.py
```

浏览器访问 <http://localhost:5000>。

### 测试账号（密码统一 `abc123`）

| 角色 | 账号 | 说明 |
|---|---|---|
| 教师 | `liubo` | 教「数据库原理」「操作系统」 |
| 教师 | `dianachen` | 教「计算机网络」 |
| 学生 | `alice` | 选了三门课 |
| 学生 | `charlie` / `david` / `emily` / `frank` | 选课组合不同，用于演示权限差异 |

### 启用真实大模型（可选）

不配置也能用：系统会降级为「向量检索摘要 + 引用」，全链路照常可演示。

```bash
export DEEPSEEK_API_KEY=sk-xxxx     # 可选：DEEPSEEK_MODEL（默认 deepseek-flash）
python app.py
```

---

## 三、重要：停止服务的方式

SeekDB 嵌入式实例**只有正常关闭才会把数据写回数据目录**
（默认 `~/seekdb-labs/project2/data/seekdb_project2.db`，可用环境变量 `SEEKDB_DB_DIR` 覆盖）。
被 `SIGKILL` / 强制结束会丢库，下次连接报 `Unknown database 'project2'`。

```bash
# 正确：发送 SIGTERM，程序会 close() 落盘
pkill -TERM -f '[p]ython app.py'
```

`app.py` 已用 `try/finally` + `db.py` 的 SIGTERM 处理器兜底；
**不要**用任务管理器的「结束进程」或 `kill -9`。

若数据库已损坏：重新执行 `python init_db.py && python rag_index.py rebuild` 即可（会重置为 seed 数据）。

---

## 四、目录结构

```
project2/
├── app.py                 # Flask 应用：登录/选课/资料/笔记/问答 全部路由
├── db.py                  # 共享连接层（单实例 + 线程锁 + 退出落盘）
├── rag_index.py           # 检索管道：文本抽取/切块/嵌入/写入 chunk/增量同步/retrieve
├── llm.py                 # DeepSeek 客户端（失败自动降级）
├── init_db.py             # 初始化：schema.sql + seed.sql + P1 验证查询
├── schema.sql             # 8 张表 DDL（含约束、索引与设计注释）
├── seed.sql               # 演示数据（2 教师 / 5 学生 / 3 课 / 10 资料 / 10 笔记）
├── queries.sql            # 关键业务 SQL 与统计查询（19 条，含视图与向量检索）
├── er_diagram.md          # ER 图与关系模式说明
├── templates/             # Jinja2 模板（base/login/home/course_detail/ask/error）
├── uploads/               # 上传的教学资料（运行时生成）
├── p0_probe.py            # P0 技术能力验证脚本
├── _test_p3.py            # P3 资料与笔记测试
├── _test_p4.py            # P4 检索管道测试（14 项）
├── p6_exception_test.sh   # P6 异常场景演练（编排 + HTTP 用例）
├── p6_prep.py             # P6 准备：快照基线 + 制造满员课程
├── p6_verify.py           # P6 校验：数据一致性 + 恢复容量
├── p7_features_test.sh    # P7 功能补齐验证（课程管理/资料修改/个人信息/查询）
├── p7_cleanup.py          # P7 测试收尾：清理测试课程
├── p8_student_material_test.sh  # P8 学生私有学习资料验证
└── p8_verify.py           # P8 收尾：索引清理校验 + 测试数据清理
```

---

## 五、功能与权限

### 教师
- 新建 / 编辑课程（名称、容量、学分、学期、状态；容量不得小于已选人数）
- 查看自己课程的选课统计与选课学生名单（姓名 / 用户名 / 选课时间）
- 上传资料（仅限自己教的课；类型白名单 pdf/doc/docx/txt/md/ppt/pptx；≤20MB）
- 修改资料标题/简介（标题参与检索，自动重建该资料向量索引）
- 软删除资料（`status='deleted'`，同时清理其向量分块）
- 智能问答（检索范围为**自己所教课程**的公开资料）

### 学生
- 浏览 / 搜索课程（关键字、学期、学分筛选），选课 / 退课（容量与重复选课约束、事务保证）
- 下载**已选课程**的资料；按关键字、类型筛选资料
- 上传 / 修改 / 删除自己的**私有学习资料**（仅本人可见，参与本人问答检索）
- 在已选课程下写笔记 / 编辑 / 删除（服务端校验归属）
- 智能问答（检索范围 = **已选课程的公开资料 ∪ 自己的私有资料/笔记**）

### 公共
- 个人中心：查看账号信息与统计（教师：课程数/资料数；学生：选课数/笔记数/提问数）、修改密码

### 智能问答（RAG）流程
1. 问题向量化（384 维）
2. 一条 SQL 内完成「权限过滤 + `ORDER BY L2_DISTANCE` + Top-K」
3. 组装带编号的参考资料提示词 → 调 DeepSeek（无 Key 则输出检索摘要）
4. 答案 + 引用写入 `qa_log` / `qa_citation`，页面展示可点击的来源

---

## 六、常见问题

| 现象 | 原因 / 处理 |
|---|---|
| `SeekDB Python binding could not be imported` | 在 Windows 原生 Python 下运行。必须进 WSL2 Ubuntu |
| `Unknown database 'project2'` | 数据目录被清空或上次非正常退出。重新 `init_db.py` + `rag_index.py rebuild` |
| `Can't connect to local server through socket` | 有另一个进程（如 app）占着数据库。先停 app，再跑 init/脚本 |
| 数据库文件在哪 | 默认 `~/seekdb-labs/project2/data/seekdb_project2.db`（勿放 `/tmp`，可能被清理） |
| 嵌入模型下载很慢 | 首次会自动下载 86MB ONNX 模型，只发生一次 |
| 页面提示“检索摘要模式” | 未设置 `DEEPSEEK_API_KEY`，属预期的降级行为 |
