# 题目二 · 智能课程管理与学习知识库系统（SeekDB + RAG）

一个基于 **SeekDB 嵌入式数据库** 的课程管理 Web 系统，覆盖教师开课、学生选课（事务/容量约束）、
教学资料上传与权限控制、个人笔记，以及基于向量检索的 **课程知识库问答（RAG）**。

数据库同时承担三类职责：

| 角色 | 实现 |
|---|---|
| 业务库 | 账户超类/子类（account + student + teacher）/ 课程 / 选课 / 选退履历 / 教师资料 / 学生私有资料 / 学生笔记 / 教师备课笔记 / 问答日志，14 张表（含倒排索引表），外键 + CHECK + UNIQUE + 事务 |
| 向量库 | `doc_chunk` 表内 `VECTOR(384)` 列 + `L2_DISTANCE` 排序，权限过滤与向量检索**同一条 SQL** |
| 关键词索引 | `chunk_term` 倒排表（中文二元组 / 英文词），支撑 BM25 与混合检索 |
| 日志/溯源 | `qa_log` + `qa_citation`，回答可回溯到具体资料或笔记片段，并驱动教师端学情分析 |

> 账号建模采用教材标准的**超类-子类**映射：`account` 只放登录与公共属性，`student` / `teacher`
> 用同主键 1:1 继承，学生的累计学分（`total_credits`）因此有合法落点，学号/工号的唯一性仍由
> `account` 主键保证。学院是师生共有的属性，放在超类 `account.department`；课程用
> `course.open_department` 限定可选学生的学院范围（为空表示全校开放），选课时在事务内校验。
> 资料与笔记也按角色拆分为 `teacher_material` / `student_material` /
> `student_note` / `teacher_note`，可见性由"在哪张表"决定，不存在可写错的 visibility 状态列。

---

## 一、运行环境

- **操作系统**：Windows + WSL2 Ubuntu（SeekDB 嵌入式 Python 绑定目前只提供 Linux 版本）
- **Python**：3.10+（实测 3.12）
- **必装依赖**：`flask`、`werkzeug`、`seekdb`、`pyseekdb`（含 `onnxruntime` / `tokenizers`）、`python-docx`、`pypdf`

```bash
# 在 WSL2 Ubuntu 中执行
python3 -m venv ~/seekdb-labs/project2/.venv
source ~/seekdb-labs/project2/.venv/bin/activate
pip install flask werkzeug "seekdb>=1.4.0" "pyseekdb==1.4.0.post1" python-docx pypdf
```

> 嵌入模型说明：pyseekdb 自带的默认模型是英文 `all-MiniLM-L6-v2`（384 维，约 86MB），
> 对中文课程语料的语义区分度很低（评测集上纯向量 Hit@1 仅 0.167）。
> 本项目默认改用多语言 `paraphrase-multilingual-MiniLM-L12-v2`（384 维，约 130MB），
> 首次使用时自动从 `hf-mirror.com` 下载到 `~/.cache/pyseekdb/zh_embedding/`，之后离线可用；
> 下载失败会自动回退英文模型，也可用 `EMBEDDING_BACKEND=minilm` 强制回退。
> 两种模型维度均为 384，与 `schema.sql` 中 `VECTOR(384)` 严格一致。

---

## 二、启动步骤

```bash
cd /mnt/d/课件报告/大三上/数据库/实验/大实验/project2
source ~/seekdb-labs/project2/.venv/bin/activate

# 1) 初始化数据库（建库 + 建表 + 灌 seed 数据）
python init_db.py

# 2) 建立/重建向量索引与倒排索引（资料 + 笔记 → 切块 → 嵌入 → doc_chunk / chunk_term）
python rag_index.py rebuild

# 3) 启动 Web 服务
python app.py
```

浏览器访问 <http://localhost:5000>。

### 局域网访问（本机作为服务器）

如果希望同一 Wi-Fi / 局域网内的其他电脑或手机访问，在 Windows 下双击根目录的
`局域网访问.bat`，按提示允许管理员权限即可。脚本会：

1. 检查/启动 WSL 里的 Flask 服务；
2. 读取 Windows 局域网 IP 和 WSL IP；
3. 在 Windows 上配置端口转发和防火墙规则；
4. 打印类似 `http://192.168.1.23:5000` 的访问地址。

其他设备用这个地址访问即可。注意：

- WSL2 是 NAT 模式时，必须做 Windows 端口转发；脚本会自动配置。如果已经是 mirrored 模式，
  脚本会检测到同一个 IP 并跳过端口转发。
- 每次重启 WSL 后 IP 可能变化，重新运行一次 `局域网访问.bat` 即可刷新转发规则。
- 校园网如果开启了 AP 隔离，同一 Wi-Fi 下的设备也可能互相访问不了，可以换手机热点测试。
- 不要把 5000 端口直接映射到公网；演示前建议修改默认密码。未设置
  `APP_SECRET_KEY` 时每次启动会随机生成密钥（重启后需重新登录）；想保持登录态就自行设置一个。

手动排查时可用：

```powershell
# WSL 的 IP
wsl -e bash -lc "hostname -I"

# Windows 的局域网 IP（PowerShell）
Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway } |
  Select-Object InterfaceAlias, IPv4Address, IPv4DefaultGateway
```

登录入口：`/login` 为身份选择页，学生入口 `/login/student`，教师入口 `/login/teacher`。
两套入口共用同一张 `user` 表与同一套认证逻辑，登录后的工作台由数据库中的角色决定。

### 测试账号（初始密码 = q + 学号/工号后三位）

| 角色 | 账号 | 初始密码 | 说明 |
|---|---|---|---|
| 教师 | `T1001` | `q001` | 刘博，教「数据库原理」「操作系统」 |
| 教师 | `T1002` | `q002` | 陈娟，教「计算机网络」「编译原理」 |
| 教师 | `T1003` | `q003` | 王芳，教「数据结构」「算法设计与分析」 |
| 教师 | `T1004` | `q004` | 赵磊，教「计算机组成原理」「数字逻辑」 |
| 教师 | `T1005` | `q005` | 孙宇，教「软件工程」「Web 应用开发」 |
| 教师 | `T1006` | `q006` | 林慧，教「人工智能导论」「机器学习基础」 |
| 学生 | `202700130101` | `q101` | 王爱丽，选了五门课，资料/笔记最全 |
| 学生 | `202700130102` ~ `202700130105` | `q102` ~ `q105` | 张查理 / 李大伟 / 赵艾米 / 周明翰，选课组合不同 |

学生共 25 个账号，学号 `202700130101` ~ `202700130125`，密码为 `q` + 学号后三位
（例如 `202700130101` → `q101`）；教师工号 `T1001` ~ `T1006`，密码为 `q` + 工号后三位。
用户名列存储学号/工号，真实姓名可以重名，不影响登录。全部选课关系见 `seed.sql`。

> 满员异常演示：课程「编译原理」（ID 12）容量设为 5，已有 5 人选课。
> 学生首页仍保留「选课」按钮，点击后前端弹窗提示「人满，选课失败」；
> 服务端同样保留容量检查，绕过前端直接提交会由事务回滚并提示「该课已满」。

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
├── app.py                 # Flask 应用：登录/选课/资料/笔记/问答/学情分析 全部路由
├── db.py                  # 共享连接层（单实例 + 线程锁 + 退出落盘）
├── rag_index.py           # 检索管道：抽取/切块/嵌入/倒排索引/增量同步/向量+BM25+门控混合
├── zh_embedder.py         # 多语言嵌入后端（384 维，自动下载 + 失败回退）
├── analytics.py          # 教师端学情分析：qa_log / qa_citation 实时聚合
├── eval_retrieval.py      # 检索效果评测：纯向量 / BM25 / 混合 对比
├── eval_set.json          # 40 条标注评测问题（30 术语题 + 10 改写题）
├── llm.py                 # DeepSeek 客户端（失败自动降级）
├── init_db.py             # 初始化：schema.sql + seed.sql + P1 验证查询
├── schema.sql             # 9 张表 DDL（含约束、索引与设计注释）
├── seed.sql               # 演示数据（6 教师 / 25 学生 / 12 课 / 20 资料 / 10 笔记 / 12 条问答）
├── seed_docs/             # 20 份真实课程资料正文（建索引时抽取）
├── queries.sql            # 关键业务 SQL 与统计查询（24 条，含视图、向量与学情查询）
├── er_diagram.md          # ER 图与关系模式说明
├── templates/             # Jinja2 模板（base/login/home/course_detail/ask/analytics/error）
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

运行 `eval_retrieval.py` 后会在同目录生成 `eval_results.md`（评测结果，不参与运行）。

---

## 五、功能与权限

### 教师
- 新建 / 编辑课程（名称、容量、学分、学期、状态；容量不得小于已选人数）
- 查看自己课程的选课统计与选课学生名单（姓名 / 学号 / 选课时间，每 5 秒自动刷新）
- 上传资料（仅限自己教的课；类型白名单 pdf/doc/docx/txt/md/ppt/pptx；≤20MB）
- 修改资料标题/简介（标题参与检索，自动重建该资料向量索引）
- 软删除资料（`status='deleted'`，同时清理其向量分块）
- 智能问答（检索范围为**自己所教课程**的公开资料）
- 学情分析：高频问题、资料引用排行、零引用资料预警、课程知识库覆盖率

### 学生
- 浏览 / 搜索课程（关键字、学期、学分筛选），选课 / 退课（容量与重复选课约束、事务保证）
- 下载**已选课程**的资料；按关键字、类型筛选资料
- 上传 / 修改 / 删除自己的**私有学习资料**（仅本人可见，参与本人问答检索）
- 在已选课程下写笔记 / 编辑 / 删除（服务端校验归属）
- 智能问答（检索范围 = **已选课程的公开资料 ∪ 自己的私有资料/笔记**）

### 公共
- 个人中心：查看账号信息与统计（教师：课程数/资料数；学生：选课数/笔记数/提问数）、修改密码

### 并发控制
- 每次请求新建连接，不再用应用层全局锁串行化；每条连接显式设置 `READ COMMITTED`
- 选课 / 退课事务按固定顺序 `SELECT ... FOR UPDATE` 锁学生行、课程行
- 显式锁在事务前段一次获取、`COMMIT/ROLLBACK` 才释放，接近严格两段锁；
  固定“学生行 → 课程行”的顺序属于有序加锁的死锁预防
- 学生行保护学期 20 学分上限，课程行保护容量；行锁层面不同资源不互相阻塞，同一资源排队
  （嵌入式 SeekDB 是单写者，底层物理写仍可能串行）
- 日志、检查点、undo/redo 由 SeekDB 引擎负责；应用层只保证正常 `close` / `SIGTERM` 落盘
- 验证脚本：`python verify_row_lock.py`（独立临时库，不影响演示数据）
- 教学演示：`python serializability_demo.py`（优先图判环，不连数据库）

### 智能问答（RAG）流程
1. 问题向量化（多语言模型，384 维）；同时按中文二元组 / 英文词切词
2. 两路召回：向量 Top30（`L2_DISTANCE`）+ 关键词 Top30（`chunk_term` 倒排 + BM25），
   两路的权限过滤都在 SQL 的 WHERE 中下推
3. 门控选择：BM25 归一化置信度 ≥ 0.25 时用关键词结果（术语/缩写更准），
   否则用向量结果（改写问法的语义兜底）；再组装带编号的参考资料提示词 → 调 DeepSeek
4. 答案 + 引用写入 `qa_log` / `qa_citation`，页面展示可点击的来源

问答页可切换 **门控混合 / 纯向量 / 纯关键词 / 朴素 RRF** 四种模式，用于现场对比同一问题的引用差异。

---

## 六、检索效果评测

`eval_set.json` 内置 40 条人工标注问题（30 条术语题 + 10 条改写问法，覆盖 3 门课、10 份资料），
用于对比四种检索方式：

```bash
# 先停掉 app.py（嵌入式单写者）
pkill -TERM -f '[p]ython app.py'

source ~/seekdb-labs/project2/.venv/bin/activate
cd /mnt/d/课件报告/大三上/数据库/实验/大实验/project2
python eval_retrieval.py
```

输出同目录 `eval_results.md`，包含：

| 指标 | 含义 |
|---|---|
| Hit@1 | 第一名是否命中正确资料来源 |
| Recall@5 | 前 5 条是否包含正确来源 |
| MRR@5 | 正确来源首次出现名次的倒数均值 |
| 平均耗时 | 单题检索耗时（毫秒） |
| 越权条数 | 返回结果中违反权限边界的条数，应为 0 |

同时输出「门控混合相对各基线的提升 / 下降题数」、分题型指标与逐题名次，
可直接作为实验报告的检索效果对比表。

实测结果（40 题，K=5，越权条数均为 0）：

| 检索方式 | Hit@1 | Recall@5 | MRR@5 | 平均耗时(ms) |
|---|---|---|---|---|
| 纯向量（多语言模型） | 0.750 | 0.925 | 0.826 | 9.6 |
| 纯关键词 BM25 | 0.825 | 0.925 | 0.858 | 4.6 |
| 朴素 RRF 融合 | 0.825 | 0.975 | 0.885 | 13.1 |
| **门控混合（默认）** | **0.875** | **0.975** | **0.915** | 5.2 |

分题型看：术语题上门控混合与 BM25 持平（Hit@1 0.967、Recall@5 1.000）；
改写题上 BM25 只有 0.400 / 0.700，门控混合提升到 0.600 / 0.900。
另外，把默认英文 `all-MiniLM-L6-v2` 换成本项目的多语言模型后，同一组术语题的纯向量
Hit@1 从 0.167 提升到 0.800——这组 ablation 说明"默认模型直接套壳"在中文场景并不可用。

**旧库升级**：`chunk_term` 是新增表，但**不需要清空业务数据**。直接执行
`python rag_index.py rebuild` 会自动补建该表并重建派生索引；只有全新环境才需要 `init_db.py`。

---

## 七、常见问题

| 现象 | 原因 / 处理 |
|---|---|
| `SeekDB Python binding could not be imported` | 在 Windows 原生 Python 下运行。必须进 WSL2 Ubuntu |
| `Unknown database 'project2'` | 数据目录被清空或上次非正常退出。重新 `init_db.py` + `rag_index.py rebuild` |
| `Can't connect to local server through socket` | 有另一个进程（如 app）占着数据库。先停 app，再跑 init/脚本 |
| 数据库文件在哪 | 默认 `~/seekdb-labs/project2/data/seekdb_project2.db`（勿放 `/tmp`，可能被清理） |
| 嵌入模型下载很慢 | 首次会自动下载嵌入模型（英文 86MB / 多语言 130MB），只发生一次；失败可 `EMBEDDING_BACKEND=minilm` 回退 |
| 页面提示“检索摘要模式” | 未设置 `DEEPSEEK_API_KEY`，属预期的降级行为 |
