"""题目二 Flask 应用 —— P2 业务主干

启动方式 (WSL2):
    source ~/seekdb-labs/project2/.venv/bin/activate
    cd /mnt/d/课件报告/大三上/数据库/实验/大实验/project2
    python app.py

浏览器访问: http://localhost:5000

说明:
    启动前先跑过 init_db.py 初始化数据库.
    数据目录见 db.py (默认 ~/seekdb-labs/project2/data/seekdb_project2.db).
    DB 连接层已抽到 db.py, 与 rag_index.py 共用同一个嵌入式实例.
"""
import os, secrets, sys, uuid
from decimal import Decimal
from contextlib import contextmanager
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from flask import (Flask, request, render_template, redirect, url_for,
                   session, flash, abort, send_file, jsonify)

# ---- SeekDB 连接 (共享层, 见 db.py) ----
import db as seekdb_db
import seekdb
import rag_index  # P4: 检索管道, 与 app 共用 db 实例
import llm         # P5: DeepSeek 客户端 (无 Key 自动降级)
import analytics   # 学情分析: qa_log / qa_citation 聚合

DB_DIR = seekdb_db.DB_DIR
DB_NAME = seekdb_db.DB_NAME


@contextmanager
def get_conn():
    """每次请求新建 connection, 结束自动关闭. 复用 db.py 的同一嵌入式实例."""
    with seekdb_db.conn() as c:
        yield c


def _esc(s: str) -> str:
    # 反斜杠在 MySQL 字符串里是转义符, 先转义它, 再转义单引号
    return str(s).replace("\\", "\\\\").replace("'", "''")


def _fmt(sql: str, params: tuple) -> str:
    """把 %s 占位符按顺序替换为带引号字符串或裸数字.
    约定: %s 替换, None 输出 NULL, 字符串自动加单引号, 数字直接输出."""
    result = []
    i = 0
    p = 0
    while i < len(sql):
        if sql[i:i+2] == "%s":
            val = params[p]
            if val is None:
                # str(None) 会得到 'None', 被数据库当成列名报错, 必须输出 SQL 的 NULL
                result.append("NULL")
            elif isinstance(val, str):
                result.append(f"'{_esc(val)}'")
            else:
                result.append(str(val))
            p += 1
            i += 2
        else:
            result.append(sql[i])
            i += 1
    return "".join(result)


def query(sql: str, params: tuple = (), fetch: str = "all"):
    sql = _fmt(sql, params)
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(sql)
        if fetch == "all":
            return cur.fetchall()
        if fetch == "one":
            return cur.fetchone()
        return None


def execute(sql: str, params: tuple = ()):
    sql = _fmt(sql, params)
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(sql)


def execute_and_lastid(sql: str, params: tuple = ()):
    """执行 INSERT 并返回自增主键 (LAST_INSERT_ID)."""
    sql = _fmt(sql, params)
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(sql)
        cur.execute("SELECT LAST_INSERT_ID()")
        return cur.fetchone()[0]


def _try_index(fn, *args):
    """增量建索引用: 失败只记日志 + flash, 不打断主业务流程."""
    try:
        fn(*args)
    except Exception as e:
        print(f"[app.py] 索引失败 {fn.__name__}{args}: {e}")


def ensure_enroll_log_table():
    """旧库升级保护: enroll_log 不存在时补建, 避免未重新初始化的库写日志报错.

    只新建派生日志表, 不动 user / course / enrollment 等业务数据.
    """
    execute("""
        CREATE TABLE IF NOT EXISTS enroll_log (
            log_id INT AUTO_INCREMENT PRIMARY KEY,
            student_id VARCHAR(50) NOT NULL,
            course_id INT NOT NULL,
            action VARCHAR(20) NOT NULL CHECK (action IN ('enroll','drop')),
            action_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            course_name VARCHAR(100) NOT NULL,
            credits DECIMAL(3,1) NOT NULL,
            semester VARCHAR(20) NOT NULL,
            remark VARCHAR(255),
            FOREIGN KEY (student_id) REFERENCES student(username)
                ON DELETE CASCADE ON UPDATE CASCADE,
            FOREIGN KEY (course_id) REFERENCES course(course_id)
                ON DELETE RESTRICT ON UPDATE CASCADE,
            INDEX idx_enroll_log_student_time (student_id, action_at),
            INDEX idx_enroll_log_course (course_id)
        ) ENGINE=InnoDB
    """)


def _column_exists(table, column):
    """探测某张表是否已有某个列: 查一次该列, 报错就说明还没有."""
    try:
        query(f"SELECT {column} FROM {table} LIMIT 1")
        return True
    except Exception:
        return False


def ensure_department_columns():
    """旧库升级保护: 补 account.department / course.open_department 并回填学院。

    学院是师生共有属性, 放在超类 account; 课程用 open_department 限定可选范围
    (空 = 全校开放)。新库由 schema.sql 建好, 旧库在这里自动补列, 避免未重新
    初始化时选课校验直接报错。回填只写新列, 不动任何已有业务数据。
    """
    if not _column_exists("account", "department"):
        execute("ALTER TABLE account ADD COLUMN department VARCHAR(100)")
        # 教师沿用旧 teacher.department (如果该列还在); 学生按专业映射到学院。
        if _column_exists("teacher", "department"):
            for uname, dept in query("SELECT username, department FROM teacher "
                                     "WHERE department IS NOT NULL"):
                execute("UPDATE account SET department=%s WHERE username=%s", (dept, uname))
        for major, dept in (("计算机科学与技术", "计算机学院"), ("软件工程", "软件学院")):
            for (uname,) in query("SELECT username FROM student WHERE major=%s", (major,)):
                execute("UPDATE account SET department=%s "
                        "WHERE username=%s AND department IS NULL", (dept, uname))
    if not _column_exists("course", "open_department"):
        execute("ALTER TABLE course ADD COLUMN open_department VARCHAR(100)")


def sync_total_credits():
    """启动时校准 student.total_credits, 返回修正的人数.

    缓存口径 = 在选且课程 status='active' 的学分之和 (与 v_student_credits、init_db.py 一致).
    旧版本关闭/取消课程时没有同步缓存, 这里把遗留的偏差一次性改正;
    正常情况下修正人数应为 0.
    """
    fixed = 0
    for uname, cached, real in query("""
        SELECT s.username, s.total_credits,
               COALESCE(SUM(CASE WHEN c.status = 'active' THEN c.credits END), 0)
        FROM student s
        LEFT JOIN enrollment e ON e.student_id = s.username
        LEFT JOIN course c ON c.course_id = e.course_id
        GROUP BY s.username, s.total_credits
    """):
        if Decimal(str(cached)) != Decimal(str(real)):
            execute("UPDATE student SET total_credits=%s WHERE username=%s", (real, uname))
            fixed += 1
    return fixed


def department_options():
    """可选学院列表: 取自账号表里已登记的学院, 供开课/编辑表单的下拉使用."""
    return [r[0] for r in query(
        "SELECT DISTINCT department FROM account "
        "WHERE department IS NOT NULL AND department <> '' ORDER BY department")]


def clean_open_department(raw):
    """校验表单传来的开放学院: 返回 (值, 是否合法)。

    空串表示全校开放; 非空值必须出现在已登记的学院列表里, 防止教师写入
    一个不存在的学院名, 导致所有学生都选不了这门课。
    """
    val = (raw or "").strip()
    if not val:
        return "", True
    if val not in department_options():
        return val, False
    return val, True


# ---- Flask App ----
app = Flask(__name__)
# session 靠这个密钥签名, 写死在源码里等于任何人都能伪造登录态.
# 没配置 APP_SECRET_KEY 时每次启动随机生成: 代价只是重启后需要重新登录.
app.secret_key = os.getenv("APP_SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CREDITS_PER_SEMESTER"] = Decimal(
    os.getenv("MAX_CREDITS_PER_SEMESTER", "20"))
# 请求体上限: 比业务上限(20MB)多留 2MB 给 multipart 开销, 防止超大请求先落盘
app.config["MAX_CONTENT_LENGTH"] = 22 * 1024 * 1024


# 验收重点：登录态由服务端 session 判断，未登录请求不能进入业务路由。
def login_required(f):
    @wraps(f)
    def wrap(*a, **kw):
        if "username" not in session:
            flash("请先登录", "warning")
            return redirect(url_for("login", next=request.path))
        return f(*a, **kw)
    return wrap


# 验收重点：角色权限在服务端强制执行，不能只靠前端隐藏按钮。
def role_required(*roles):
    def deco(f):
        @wraps(f)
        def wrap(*a, **kw):
            if session.get("role") not in roles:
                abort(403)
            return f(*a, **kw)
        return wrap
    return deco


# ---- 辅助 ----
def current_user():
    """返回 (username, role, real_name); 未登录返回 None. 下标: 0 学号/工号, 1 角色, 2 姓名."""
    if "username" not in session:
        return None
    return query("SELECT username, role, real_name FROM account WHERE username=%s",
                 (session["username"],), fetch="one")


def is_my_course(course_id, teacher_id):
    """课程是否归该教师所有."""
    return query("SELECT course_id FROM course WHERE course_id=%s AND teacher_id=%s",
                 (course_id, teacher_id), fetch="one") is not None


def is_enrolled(course_id, student_id):
    """学生是否在选该课 (enrollment 物理删除, 查到行即代表在选)."""
    return query("SELECT enrollment_id FROM enrollment "
                 "WHERE student_id=%s AND course_id=%s",
                 (student_id, course_id), fetch="one") is not None


def _is_safe_next(nxt):
    """登录后的跳转地址只允许站内绝对路径, 防开放重定向.

    反斜杠和控制字符也要拒绝: "/<Tab>/evil.com" 中的 Tab 会在跳转时被去掉,
    变成 "//evil.com" 而跳到外部网站.
    """
    return (nxt.startswith("/") and not nxt.startswith("//")
            and "\\" not in nxt and nxt.isprintable())


# ---- 登录 / 登出 ----
def _login_view(portal=None):
    """学生 / 教师共用同一套认证, portal 只决定入口页面的文案与样式."""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        row = query("SELECT username, password_hash, role, real_name "
                    "FROM account WHERE username=%s", (username,), fetch="one")
        if row is None:
            flash("账号或密码错误", "danger")
        elif not check_password_hash(row[1], password):
            flash("账号或密码错误", "danger")
        else:
            session.clear()
            session.update(username=row[0], role=row[2], real_name=row[3])
            flash(f"欢迎, {row[3]}!", "success")
            nxt = (request.args.get("next") or request.form.get("next") or "").strip()
            if not _is_safe_next(nxt):
                nxt = url_for("home")
            return redirect(nxt)
    stats = query(
        "SELECT (SELECT COUNT(*) FROM course WHERE status='active'), "
        "(SELECT COUNT(*) FROM teacher_material WHERE status='active')",
        fetch="one",
    ) or (0, 0)
    return render_template("login.html", archive_stats=stats, portal=portal)


@app.route("/login", methods=["GET", "POST"])
def login():
    """默认入口: 选择学生 / 教师门户."""
    return _login_view(None)


@app.route("/login/student", methods=["GET", "POST"])
def login_student():
    return _login_view("student")


@app.route("/login/teacher", methods=["GET", "POST"])
def login_teacher():
    return _login_view("teacher")


@app.route("/logout")
def logout():
    session.clear()
    flash("已退出登录", "info")
    return redirect(url_for("login"))


# ---- 主页 ----
@app.route("/")
@login_required
def home():
    u = current_user()
    kw = request.args.get("q", "").strip()
    if u[1] == "teacher":
        # 教师: 自己教的课 + 每课选课统计 (支持按课程名筛选)
        sql = """
        SELECT c.course_id, c.name, c.capacity, c.status,
               COUNT(e.enrollment_id) AS enrolled, c.credits, c.open_department
        FROM course c
        LEFT JOIN enrollment e ON c.course_id = e.course_id
        WHERE c.teacher_id = %s"""
        params = [u[0]]
        if kw:
            sql += " AND c.name LIKE %s"
            params.append(f"%{kw}%")
        sql += (" GROUP BY c.course_id, c.name, c.capacity, c.status, c.credits,"
                " c.open_department ORDER BY c.course_id")
        rows = query(sql, tuple(params))
        return render_template("teacher_home.html", user=u, courses=rows, kw=kw)
    else:
        # 学生: 已选课程 + 全部可开课 (未选的, 支持课程/教师/学期/学分筛选)
        sem = request.args.get("semester", "").strip()
        cr = request.args.get("credits", "").strip()
        # 注意：列顺序必须与下方 open_courses 查询保持一致（8 列），
        # 模板用同一套下标渲染两张列表，否则会出现“学期显示成学院”这类错位。
        enrolled = query("""
        SELECT c.course_id, c.name, c.capacity, t.real_name AS teacher,
               (SELECT COUNT(*) FROM enrollment e2
                 WHERE e2.course_id = c.course_id) AS enrolled,
               c.credits, c.semester, c.open_department
        FROM enrollment e
        JOIN course c ON e.course_id = c.course_id
        JOIN account t ON c.teacher_id = t.username
        WHERE e.student_id = %s AND c.status = 'active'
        ORDER BY c.course_id
        """, (u[0],))
        sql = """
        SELECT c.course_id, c.name, c.capacity, t.real_name AS teacher,
               COUNT(e2.enrollment_id) AS enrolled, c.credits, c.semester,
               c.open_department
        FROM course c
        JOIN account t ON c.teacher_id = t.username
        LEFT JOIN enrollment e2 ON c.course_id = e2.course_id
        WHERE c.status='active'
          AND c.course_id NOT IN (
              SELECT course_id FROM enrollment
              WHERE student_id=%s
          )"""
        params = [u[0]]
        if kw:
            sql += " AND (c.name LIKE %s OR t.real_name LIKE %s)"
            params += [f"%{kw}%", f"%{kw}%"]
        if sem:
            sql += " AND c.semester = %s"
            params.append(sem)
        if cr:
            try:
                credits_val = float(cr)
            except ValueError:
                cr = ""      # 非法学分输入忽略, 不参与筛选
            else:
                sql += " AND c.credits = %s"
                params.append(credits_val)
        sql += (" GROUP BY c.course_id, c.name, c.capacity, t.real_name, c.credits,"
                " c.semester, c.open_department ORDER BY c.course_id")
        open_courses = query(sql, tuple(params))
        semesters = query("SELECT DISTINCT semester FROM course "
                          "WHERE status='active' ORDER BY semester")
        credit_opts = query("SELECT DISTINCT credits FROM course "
                            "WHERE status='active' ORDER BY credits")
        credit_rows = query("""
        SELECT c.semester, COALESCE(SUM(c.credits), 0)
        FROM enrollment e
        JOIN course c ON e.course_id = c.course_id
        WHERE e.student_id = %s AND c.status = 'active'
        GROUP BY c.semester ORDER BY c.semester
        """, (u[0],))
        credit_usage = {r[0]: Decimal(str(r[1])) for r in credit_rows}
        # 累计总学分读 student 表的缓存列 (由选课/退课事务维护), 不再每次 SUM
        tc = query("SELECT total_credits FROM student WHERE username=%s",
                   (u[0],), fetch="one")
        total_credits = Decimal(str(tc[0])) if tc else Decimal("0")
        # 学生所属学院: 只用于页面提示"这门课是否对我开放", 真正的拦截在选课事务里
        dept_row = query("SELECT department FROM account WHERE username=%s",
                         (u[0],), fetch="one")
        my_dept = dept_row[0] if dept_row else None
        return render_template("student_home.html", user=u,
                               enrolled=enrolled, open_courses=open_courses, kw=kw,
                               semesters=semesters, credit_opts=credit_opts,
                               credit_usage=credit_usage,
                               total_credits=total_credits,
                               credit_limit=app.config["MAX_CREDITS_PER_SEMESTER"],
                               my_dept=my_dept,
                               sem=sem, cr=cr)


# ---- 选课 (P2 核心事务) ----
@app.route("/enroll/<int:course_id>", methods=["POST"])
@login_required
@role_required("student")
def enroll(course_id):
    """学生选课核心事务：加锁 → 校验 → 写入 → 提交。

    验收讲解按以下七步展开：
      1. BEGIN：显式开启事务，连接隔离级别为 READ COMMITTED；
      2. 锁学生行：保护“本学期已选学分”和“累计学分缓存 total_credits”；
      3. 锁课程行：保护课程容量；固定“学生行 → 课程行”顺序，避免死锁；
      4. 服务端校验：课程存在且有效、是否重复选课、开放学院是否匹配、容量是否已满、学期学分是否超限；
      5. 业务写入：插入选课记录（退课为物理删除，重选即重新插入一行）；
      6. 同步写入：同一事务追加 enroll_log 快照，并更新 student.total_credits；
      7. COMMIT / ROLLBACK：全部成功才提交，任一步失败都整体回滚。
    """
    sid = session["username"]
    try:
        with get_conn() as conn:
            cur = conn.cursor()
            # 显式开启事务：后面的 SELECT ... FOR UPDATE、INSERT、UPDATE、COMMIT
            # 属于同一个事务边界。get_conn() 建立的连接是 autocommit=True，
            # 但显式 BEGIN 之后必须由 COMMIT 或 ROLLBACK 结束，避免出现“检查通过
            # 但只写入一半”的中间状态。
            cur.execute("BEGIN")
            try:
                # 加锁顺序固定为“学生行 → 课程行”，所有选课/退课事务都遵守同一顺序，
                # 不会出现事务 A 持学生锁等课程锁、事务 B 持课程锁等学生锁的循环等待。
                # 学生行锁的作用：
                #   - 串行化同一学生的并发选课，保证学期学分 SUM 不会被并发绕过；
                #   - 保护 student.total_credits 缓存，避免两个事务同时读到旧值后各加一次。
                # 课程行锁的作用：
                #   - 串行化同一课程的并发选课，保证“统计人数 → 判断容量 → 写入”原子完成。
                cur.execute(
                    f"SELECT username FROM student WHERE username='{_esc(sid)}' FOR UPDATE")
                if cur.fetchone() is None:
                    cur.execute("ROLLBACK")
                    flash("用户不存在", "danger")
                    return redirect(url_for("home"))

                # 锁课程行的同时取出课程名、容量、学分和学期：
                #   - status='active' 表示课程仍开放，已关闭或取消的课程不允许选；
                #   - 这里一次性读出后续校验和日志快照要用的字段，避免重复查询；
                #   - FOR UPDATE 让同一课程的并发选课按顺序执行，后到的事务会等待，
                #     等前面提交后再重新统计人数，因此不会把容量挤爆。
                cur.execute(
                    f"SELECT name, capacity, credits, semester, open_department FROM course "
                    f"WHERE course_id={course_id} AND status='active' FOR UPDATE")
                cap_row = cur.fetchone()
                if cap_row is None:
                    cur.execute("ROLLBACK")
                    flash("课程不存在或已关闭", "danger")
                    return redirect(url_for("home"))
                course_name = cap_row[0]
                capacity = cap_row[1]
                course_credits = Decimal(str(cap_row[2]))
                semester = cap_row[3]
                open_dept = cap_row[4]

                # 查该学生是否已经选了这门课。enrollment 采用物理删除，退课即删行，
                # 所以这里只要能查到行，就说明"当前在选"，直接拒绝，避免重复占名额。
                # UNIQUE(student_id, course_id) 在数据库层兜底：即使并发绕过了这段
                # 判断，同一门课也只会留下一条记录。
                cur.execute(
                    f"SELECT enrollment_id FROM enrollment "
                    f"WHERE student_id={sid} AND course_id={course_id}")
                if cur.fetchone() is not None:
                    cur.execute("ROLLBACK")
                    flash("你已选过该课", "warning")
                    return redirect(url_for("home"))

                # 开放学院校验：课程限定了 open_department 时，只有该学院的学生可选。
                #   - 校验放在锁内、写入之前，不通过就回滚，不产生任何选课记录；
                #   - 学生的学院取自超类 account.department（师生共有属性）；
                #   - 开放范围只对新的选课生效，已经选上的学生不受课程后续调整影响。
                if open_dept:
                    cur.execute(
                        f"SELECT department FROM account WHERE username='{_esc(sid)}'")
                    stu_row = cur.fetchone()
                    stu_dept = stu_row[0] if stu_row else None
                    if stu_dept != open_dept:
                        cur.execute("ROLLBACK")
                        flash(f"选课失败：本课程仅对 {open_dept} 开放，"
                              f"你的学院是 {stu_dept or '未填写'}", "danger")
                        return redirect(url_for("home"))

                # 容量校验必须在课程行锁之后做：此时其他选课事务无法同时基于旧人数
                # 插入记录，所以“COUNT 当前有效人数 → 与 capacity 比较 → 写入”是一段
                # 不会被打断的临界区。已选人数达到容量时直接回滚，不产生选课记录。
                cur.execute(
                    f"SELECT COUNT(*) FROM enrollment "
                    f"WHERE course_id={course_id}")
                current = cur.fetchone()[0]
                if current >= capacity:
                    cur.execute("ROLLBACK")
                    flash("该课已满", "danger")
                    return redirect(url_for("home"))

                # 按“目标课程所在学期”统计该学生已选课程的学分，而不是统计全部学期：
                #   - enrollment 里只有在选记录（退课已物理删除），因此不需要再过滤状态；
                #   - c.status='active' 只统计仍然有效的课程；
                #   - 联表 course 是为了拿到每门课的 credits，再求和；
                #   - 判断条件是 after_credits > limit，所以恰好等于上限时仍允许选课。
                cur.execute(_fmt("""
                SELECT COALESCE(SUM(c.credits), 0)
                FROM enrollment e
                JOIN course c ON e.course_id = c.course_id
                WHERE e.student_id = %s AND c.status = 'active' AND c.semester = %s
                """, (sid, semester)))
                used_credits = Decimal(str(cur.fetchone()[0]))
                after_credits = used_credits + course_credits
                credit_limit = app.config["MAX_CREDITS_PER_SEMESTER"]
                if after_credits > credit_limit:
                    cur.execute("ROLLBACK")
                    flash(f"选课失败：{semester} 学期已选 {used_credits} 学分，"
                          f"本课程 {course_credits} 学分，选课后 {after_credits} 学分，"
                          f"超过每学期 {credit_limit} 学分上限", "danger")
                    return redirect(url_for("home"))

                # 写入选课记录。退课是物理删除，重选时这里插入的是一条全新记录；
                # 上面的存在性检查已保证不会重复插入，唯一约束再做一层兜底。
                cur.execute(
                    f"INSERT INTO enrollment (student_id, course_id) "
                    f"VALUES ({sid}, {course_id})")
                # 追加一条选课履历。这里保存课程名、学分、学期“快照”，而不是只存
                # course_id：以后课程改名、改学分或换学期，历史履历仍然反映当时的真实值。
                # 该 INSERT 与上面的 enrollment 写入处于同一事务，回滚时日志一起撤销，
                # 不会出现“课没选上却多了一条履历”的情况。
                cur.execute(_fmt(
                    "INSERT INTO enroll_log "
                    "(student_id, course_id, action, course_name, credits, semester) "
                    "VALUES (%s, %s, 'enroll', %s, %s, %s)",
                    (sid, course_id, course_name, course_credits, semester)))
                # 维护 student.total_credits 累计学分缓存。它和 enrollment 在同一事务内
                # 更新，失败时一起回滚，所以不会出现“选课成功但总学分没加”的不一致。
                # 学生行锁已经保证同一学生的并发选课不会同时修改这个缓存。
                cur.execute(
                    f"UPDATE student SET total_credits = total_credits + {course_credits} "
                    f"WHERE username='{_esc(sid)}'")
                # 所有校验和写入都成功后提交。提交之后，enrollment、enroll_log 和
                # student.total_credits 三处修改才对其他事务可见，形成原子结果。
                cur.execute("COMMIT")
                flash(f"选课成功 (当前选课数 {current+1}/{capacity}，"
                      f"{semester} 学期学分 {after_credits}/{credit_limit})", "success")
            except Exception as e:
                # 事务体内任何一步抛出异常（SQL 错误、约束冲突等）都在这里统一回滚：
                # enrollment、enroll_log、student.total_credits 的修改一起撤销，
                # 数据库回到本次选课之前的状态，不留下半笔业务数据。
                cur.execute("ROLLBACK")
                raise
    except Exception as e:
        flash(f"选课失败: {e}", "danger")
    return redirect(url_for("home"))


# ---- 退课 ----
@app.route("/drop/<int:course_id>", methods=["POST"])
@login_required
@role_required("student")
def drop(course_id):
    """学生退课核心事务：物理删除选课记录，并同步扣减累计学分。

    处理流程与选课保持对称：
      1. BEGIN 开启事务；
      2. 按“学生行 → 课程行”的相同顺序加锁，避免与选课事务相向等待；
      3. 校验课程存在、该学生确实有该课的选课行；
      4. 物理删除选课行（enrollment 只表示“当前在选”，退课即不再是选课关系）；
      5. 同一事务扣减 student.total_credits，并追加一条 action='drop' 的履历；
      6. 全部成功才 COMMIT，失败整体 ROLLBACK。
    历史不会因为删除而丢失：完整的选退时间线由只追加的 enroll_log 承担。
    """
    sid = session["username"]
    try:
        with get_conn() as conn:
            cur = conn.cursor()
            # 与选课相同的事务边界：显式 BEGIN 后由 COMMIT / ROLLBACK 结束。
            cur.execute("BEGIN")
            try:
                # 加锁顺序必须与 enroll 完全一致：先学生行，再课程行。
                #   - 学生行锁：让退课扣学分与选课加学分互斥，防止并发下缓存算错；
                #   - 课程行锁：让退课释放名额与选课占用名额互斥，
                #     保证其他事务看到的人数与容量判断一致。
                cur.execute(
                    f"SELECT username FROM student WHERE username='{_esc(sid)}' FOR UPDATE")
                cur.fetchone()
                cur.execute(
                    f"SELECT name, credits, semester, status FROM course "
                    f"WHERE course_id={course_id} FOR UPDATE")
                course_row = cur.fetchone()
                if course_row is None:
                    cur.execute("ROLLBACK")
                    flash("课程不存在", "danger")
                    return redirect(url_for("home"))

                # 必须存在选课行才允许退课：未选过或已经退过的请求都在这里回滚，
                # 避免对没有选课记录的学生扣减学分。
                cur.execute(
                    f"SELECT enrollment_id FROM enrollment "
                    f"WHERE student_id={sid} AND course_id={course_id}")
                if cur.fetchone() is None:
                    cur.execute("ROLLBACK")
                    flash("未选过该课", "warning")
                    return redirect(url_for("home"))
                # 物理删除选课行：enrollment 只表示"当前在选"，退课后这条关系不再成立，
                # 名额统计随之自动释放。历史由同一事务里追加的 enroll_log 承担，
                # 删除不会丢失"曾经选过、什么时候退的"这类可追溯信息。
                cur.execute(
                    f"DELETE FROM enrollment "
                    f"WHERE student_id={sid} AND course_id={course_id}")
                # 同步扣减累计学分缓存。课程学分以加锁后读到的 course_row[1] 为准；
                # 学生行锁保证并发退课不会把 total_credits 扣成负数或重复扣减。
                # 缓存只累计 active 课程：课程关闭/取消时 course_edit 已经扣过一次，
                # 此时退课不能再扣。
                if course_row[3] == "active":
                    cur.execute(
                        f"UPDATE student SET total_credits = total_credits - "
                        f"{Decimal(str(course_row[1]))} WHERE username='{_esc(sid)}'")
                # 追加退课履历。与选课一样保存课程名、学分、学期快照，
                # 并且与上面的 UPDATE 处于同一事务：退课失败时日志一起回滚。
                cur.execute(_fmt(
                    "INSERT INTO enroll_log "
                    "(student_id, course_id, action, course_name, credits, semester) "
                    "VALUES (%s, %s, 'drop', %s, %s, %s)",
                    (sid, course_id, course_row[0], Decimal(str(course_row[1])), course_row[2])))
                # 状态修改、学分扣减、履历写入都成功后统一提交。
                cur.execute("COMMIT")
                flash("已退课", "info")
            except Exception as e:
                # 任一步失败都整体回滚，学分不会被扣掉一半，也不会只改状态不写履历。
                cur.execute("ROLLBACK")
                raise
    except Exception as e:
        flash(f"退课失败: {e}", "danger")
    return redirect(url_for("home"))


# ---- 选课履历 (追加式日志, 还原完整选/退时间线) ----
@app.route("/enrollments")
@login_required
@role_required("student")
def enrollments():
    """学生端选课履历：从 enroll_log 还原完整的选 / 退时间线。

    为什么查日志表而不是只看 enrollment：
      - enrollment 采用物理删除，只保存“当前在选”，退课行会被删掉；
      - enroll_log 是只追加的事件表，每次选课、退课都新增一行，并保存当时的
        课程名、学分和学期快照；
      - 因此同一门课即使“选 → 退 → 重选”多次，也能按时间倒序完整展示每条事件。
    子查询 current_status 用存在性判断带出该课程此刻是否仍在选，方便页面标注。
    """
    u = current_user()
    rows = query("""
    SELECT l.log_id, l.action, l.action_at, l.course_id, l.course_name,
           l.credits, l.semester,
           CASE WHEN EXISTS (SELECT 1 FROM enrollment e
                              WHERE e.student_id = l.student_id
                                AND e.course_id = l.course_id)
                THEN 'active' ELSE 'dropped' END AS current_status
    FROM enroll_log l
    WHERE l.student_id = %s
    ORDER BY l.action_at DESC, l.log_id DESC
    """, (u[0],))
    logs = []
    for r in rows:
        at = r[2]
        at_s = at.strftime("%Y-%m-%d %H:%M") if hasattr(at, "strftime") else str(at)
        logs.append({
            "log_id": r[0],
            "action": r[1],
            "action_at": at_s,
            "course_id": r[3],
            "course_name": r[4],
            "credits": r[5],
            "semester": r[6],
            "current_status": r[7],
        })
    return render_template("enroll_history.html", user=u, logs=logs)


# ============================================================
# P7: 教师课程管理 / 资料修改 / 个人信息 / 条件查询
# 本段负责教师建课与改课、课程详情的可见性判断，以及后续资料、
# 笔记和个人信息的维护。所有写操作都在服务端校验角色与课程归属，
# 不依赖前端隐藏按钮。
# ============================================================
@app.route("/courses/new", methods=["GET", "POST"])
@login_required
@role_required("teacher")
def course_new():
    """教师新建课程：GET 渲染空表单，POST 校验后写入 course 表。

    服务端校验顺序：
      1. 课程名不能为空；
      2. 容量、学分必须能转成数字；
      3. 容量限制 1-500，学分限制 0-20，拒绝负值或异常大值；
      4. 开放学院为空表示全校开放，非空时必须是账号表里已登记的学院；
      5. 全部通过后以当前教师工号作为 teacher_id 插入，状态设为 active。
    这样即使绕过前端直接提交，也不会把非法课程写进数据库。
    """
    u = current_user()
    if request.method == "POST":
        # 从表单读取原始字符串，统一去掉首尾空格；学期为空时给一个默认值。
        name = request.form.get("name", "").strip()
        capacity = request.form.get("capacity", "").strip()
        credits = request.form.get("credits", "3.0").strip()
        semester = request.form.get("semester", "").strip() or "2025-2026-1"
        # 开放学院: 空串表示全校开放, 非空值必须是账号表里已登记的学院。
        open_dept, dept_ok = clean_open_department(request.form.get("open_department", ""))
        if not name:
            flash("课程名称不能为空", "warning")
        else:
            try:
                # 表单传来的都是字符串，先转成数值，转换失败说明输入非法。
                capacity = int(capacity)
                credits = float(credits)
            except ValueError:
                flash("容量与学分必须是数字", "warning")
            else:
                # 数值范围校验：容量必须为正且不超过 500，学分必须在 0-20 之间。
                # 这些约束与数据库 CHECK 相呼应，但服务端要先给出友好提示。
                if not (0 < capacity <= 500):
                    flash("容量需在 1-500 之间", "warning")
                elif not (0 < credits <= 20):
                    flash("学分需在 0-20 之间", "warning")
                elif not dept_ok:
                    flash("开放学院不在可选范围内", "warning")
                else:
                    # teacher_id 取自当前登录教师，而不是表单参数，
                    # 防止教师伪造成其他工号把课程挂到别人名下。
                    execute("""
                    INSERT INTO course (name, teacher_id, capacity, credits, semester,
                                        open_department, status)
                    VALUES (%s, %s, %s, %s, %s, %s, 'active')
                    """, (name, u[0], capacity, credits, semester, open_dept or None))
                    flash("课程创建成功", "success")
                    return redirect(url_for("home"))
    return render_template("course_form.html", user=u, course=None,
                           departments=department_options())


@app.route("/courses/<int:course_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("teacher")
def course_edit(course_id):
    """教师编辑自己负责的课程。

    处理流程：
      1. 先按主键查课程：不存在返回 404，非本人课程返回 403；
      2. GET 直接渲染表单；POST 先校验名称、状态、容量、学分；
      3. 在事务中按"学生行 → 课程行"顺序加锁，与选课/退课事务互斥，再统计当前已选人数；
      4. 容量不能小于已选人数，否则回滚并提示；
      5. 校验全部通过才 UPDATE；学分或状态有变化时，同一事务内把差值同步到已选学生的
         total_credits 缓存（只累计 active 课程），保证缓存与对账视图一致，
         退课按当前学分扣减时也不会扣错或扣成负数；
      6. UPDATE 之后、COMMIT 之前，只有这次改动会让已选学生的学期学分变多时（调高学分、
         改学期、重新开放课程），才按修改后的数据重新统计并校验每学期学分上限，超限就
         整体回滚，不能通过改课程绕过上限（选课事务里的校验拦不住教师改课程）；
         改名称/容量、降学分、关闭课程不会让学分变多，库里已有超限学生时也允许保存。
    """
    u = current_user()
    c = query("""
    SELECT course_id, name, capacity, credits, semester, status, open_department
    FROM course WHERE course_id=%s
    """, (course_id,), fetch="one")
    # 先区分“资源不存在”和“无权修改”：前者返回 404，后者返回 403。
    # 这样既不会把 403 误报成 404，也不会向非授课教师暴露可编辑表单。
    if c is None:
        abort(404)
    if not is_my_course(course_id, u[0]):
        abort(403)
    if request.method == "POST":
        # 读取并清洗表单字段；学期为空时沿用课程原来的学期。
        name = request.form.get("name", "").strip()
        capacity = request.form.get("capacity", "").strip()
        credits = request.form.get("credits", "").strip()
        semester = request.form.get("semester", "").strip() or c[4]
        status = request.form.get("status", "active")
        # 开放学院: 空串表示全校开放, 非空值必须是账号表里已登记的学院。
        open_dept, dept_ok = clean_open_department(request.form.get("open_department", ""))
        try:
            capacity = int(capacity)
            credits = float(credits)
        except ValueError:
            flash("容量与学分必须是数字", "warning")
        else:
            # 逐项校验：名称非空、状态只能是三种合法值、容量和学分在合理范围。
            if not name:
                flash("课程名称不能为空", "warning")
            elif status not in ("active", "closed", "cancelled"):
                flash("课程状态不合法", "warning")
            elif not (0 < capacity <= 500):
                flash("容量需在 1-500 之间", "warning")
            elif not (0 < credits <= 20):
                flash("学分需在 0-20 之间", "warning")
            elif not dept_ok:
                flash("开放学院不在可选范围内", "warning")
            else:
                with get_conn() as conn:
                    cur = conn.cursor()
                    cur.execute("BEGIN")
                    try:
                        # 改学分/状态时要同步已选学生的 total_credits 缓存, 所以也要锁学生行。
                        # 加锁顺序与选课/退课一致: 先学生行, 再课程行, 避免相向等待死锁。
                        # 1) 先锁当前选了这门课的学生行;
                        cur.execute(
                            f"SELECT username FROM student WHERE username IN "
                            f"(SELECT student_id FROM enrollment WHERE course_id={course_id}) "
                            f"ORDER BY username FOR UPDATE")
                        locked = {r[0] for r in cur.fetchall()}
                        # 2) 再锁课程行, 与选课事务互斥: 防止"教师缩容量/改学分"和
                        #    "学生选课"交错; 同时读出修改前的学分、状态和学期
                        #    (非 active 课程计入缓存的学分按 0 算, 学期用于判断是否换了学期)。
                        cur.execute(
                            f"SELECT credits, status, semester FROM course "
                            f"WHERE course_id={course_id} FOR UPDATE")
                        old = cur.fetchone()
                        old_counted = Decimal(str(old[0])) if old[1] == "active" else Decimal("0")
                        old_semester = old[2]
                        # 3) 在锁内取当前选课名单（物理删除，行数即人数）。
                        cur.execute(
                            f"SELECT student_id FROM enrollment WHERE course_id={course_id}")
                        current = {r[0] for r in cur.fetchall()}
                        enrolled = len(current)
                        if current - locked:
                            # 第 1 步与第 2 步之间有新学生选上了这门课, 他的学生行没被锁住,
                            # 直接改他的学分缓存可能与他的选课事务相向等待, 回滚让教师重试。
                            cur.execute("ROLLBACK")
                            flash("选课名单刚刚发生变化，请重新提交", "warning")
                        elif capacity < enrolled:
                            # 缩小容量不能把已有学生挤掉，直接回滚并提示实际人数。
                            cur.execute("ROLLBACK")
                            flash(f"容量不能小于当前已选人数（{enrolled} 人）", "warning")
                        else:
                            # 名称、容量、学分、学期、状态一起更新，提交后对其他事务可见。
                            cur.execute(_fmt("""
                            UPDATE course SET name=%s, capacity=%s, credits=%s, semester=%s,
                                              open_department=%s, status=%s
                            WHERE course_id=%s
                            """, (name, capacity, credits, semester, open_dept or None,
                                  status, course_id)))
                            # 读回数据库实际存下的学分 (DECIMAL(3,1) 会四舍五入表单输入),
                            # 后面的缓存差值和上限判断都以它为准。
                            cur.execute(
                                f"SELECT credits FROM course WHERE course_id={course_id}")
                            new_credits = Decimal(str(cur.fetchone()[0]))
                            new_counted = new_credits if status == "active" else Decimal("0")
                            # 每学期学分上限只在"这次改动会让已选学生的学期学分变多"时才校验:
                            #   调高学分、换学期、重新开放课程 → 变多, 必须拦住超限;
                            #   改名称/容量、降学分、关闭课程 → 不会变多, 即使库里已经有学生超限
                            #   也放行, 否则老师连降学分、关闭课程这些补救动作都会被拒绝。
                            increases = (new_counted > 0
                                         and (semester != old_semester
                                              or new_counted > old_counted))
                            over_limit = []
                            if increases:
                                # 选课事务里的上限判断只能拦住学生自己选课, 拦不住教师改课程,
                                # 所以这里在锁内按修改后的数据重新统计 (学生行已加锁, 并发
                                # 选课/退课无法插队), 只要有已选学生超限就整体回滚。
                                credit_limit = app.config["MAX_CREDITS_PER_SEMESTER"]
                                cur.execute(_fmt(f"""
                                SELECT e.student_id, SUM(c.credits)
                                FROM enrollment e
                                JOIN course c ON c.course_id = e.course_id
                                WHERE e.student_id IN (SELECT student_id FROM enrollment
                                                       WHERE course_id={course_id})
                                  AND c.status = 'active' AND c.semester = %s
                                GROUP BY e.student_id
                                HAVING SUM(c.credits) > {credit_limit}
                                ORDER BY SUM(c.credits) DESC
                                """, (semester,)))
                                over_limit = cur.fetchall()
                            if over_limit:
                                # 任一已选学生超限都不保存：课程回到修改前，学分缓存也不动。
                                cur.execute("ROLLBACK")
                                flash(f"保存失败：按修改后的设置，{len(over_limit)} 名已选学生在 "
                                      f"{semester} 学期的学分会超过每学期 {credit_limit} 学分上限"
                                      f"（最高 {over_limit[0][1]} 学分，学号 {over_limit[0][0]}），"
                                      f"请降低学分，或把课程改为关闭状态", "danger")
                            else:
                                # 学分或状态变化时, 把差值同步到所有已选学生的累计学分缓存:
                                # 关闭/取消课程 → 扣掉该课学分, 重新开放 → 加回来。
                                # 差值按数据库实际存下的值算, 这样退课时按"当前学分"扣减才与
                                # 当初累加的值一致, 不会把 total_credits 扣成负数而触发 CHECK。
                                delta = new_counted - old_counted
                                if delta != 0 and enrolled:
                                    cur.execute(
                                        f"UPDATE student SET total_credits = total_credits + ({delta}) "
                                        f"WHERE username IN (SELECT student_id FROM enrollment "
                                        f"WHERE course_id={course_id})")
                                cur.execute("COMMIT")
                                flash("课程信息已更新", "success")
                                return redirect(url_for("home"))
                    except Exception:
                        # 更新失败整体回滚，课程保持修改前的值。
                        cur.execute("ROLLBACK")
                        raise
    return render_template("course_form.html", user=u, course=c,
                           departments=department_options())


# ---- 课程详情 ----
@app.route("/courses/<int:course_id>")
@login_required
def course_detail(course_id):
    """课程详情页：取课程信息，并按角色决定页面能看到哪些内容。

    注意：下面不是 CREATE VIEW，也不是建视图，只是一条带参数的普通 SELECT。
    它做三件事：
      1. 从 course 取课程基本字段，并 JOIN account 取授课教师姓名；
      2. 用子查询判断“当前登录人是否已选这门课”，结果列别名为 enrolled；
      3. WHERE course_id=%s 只取这一门课，fetch="one" 要求最多返回一行。
    查询结果 course[7] 供模板显示“已选”徽标；Python 侧再算 owner / enrolled，
    作为资料清单、私人笔记和教师名单等服务端权限判断的依据。
    """
    u = current_user()
    # 参数化查询：第一个 %s 是当前登录账号（子查询用它判断是否已选），
    # 第二个 %s 是 URL 里的课程编号。query() 负责占位符替换和转义，
    # 用户输入不会直接拼进 SQL，避免注入。
    # 子查询 c.course_id IN (SELECT ...) 只返回真/假，表示“这门课是否在当前
    # 学生的有效选课集合里”，不是新建视图，也不会修改任何数据。
    course = query("""
    SELECT c.course_id, c.name, c.capacity, c.credits, c.status,
           t.real_name AS teacher_name, t.username AS teacher_username,
           c.course_id IN (SELECT course_id FROM enrollment WHERE student_id=%s) AS enrolled,
           c.open_department
    FROM course c JOIN account t ON c.teacher_id = t.username
    WHERE c.course_id = %s
    """, (u[0], course_id), fetch="one")
    if course is None:
        # 课程不存在时返回 404，避免渲染一个没有数据的详情页。
        abort(404)
    # owner：当前用户是教师，并且这门课确实由本人负责，才允许管理课程资料。
    owner = (u[1] == "teacher" and is_my_course(course_id, u[0]))
    # enrolled：只有学生才计算有效选课状态；教师没有“选课”这一业务含义。
    enrolled = is_enrolled(course_id, u[0]) if u[1] == "student" else False
    # 资料可见性由“课程归属”和“有效选课”两个业务条件决定：
    #   - 授课教师 owner=True：可以查看并管理自己课程的公共资料；
    #   - 已选课学生 enrolled=True：可以查看该课程的教师公共资料；
    #   - 未选课学生两者都为 False：仍能浏览课程基本信息以便选课，
    #     但不会查询、也不会渲染资料清单，避免未授权内容进入页面。
    # 这是服务端查询前的判断，不是前端拿到数据后再隐藏。
    can_view_materials = owner or enrolled
    materials = []
    kw = request.args.get("q", "").strip()
    ftype = request.args.get("type", "").strip()
    if can_view_materials:
        # 教师公共资料统一在 teacher_material 表, 天然只有 "公开" 一种可见性
        sql = ("SELECT material_id, title, description, file_type, file_size, created_at "
               "FROM teacher_material WHERE course_id=%s AND status='active'")
        params = [course_id]
        if kw:
            sql += " AND (title LIKE %s OR description LIKE %s)"
            params += [f"%{kw}%", f"%{kw}%"]
        if ftype:
            sql += " AND file_type=%s"
            params.append(ftype)
        sql += " ORDER BY created_at DESC"
        materials = query(sql, tuple(params))
    notes = []
    my_materials = []
    if u[1] == "student":
        # 学生个人笔记只从 student_note 查询，并且 WHERE 固定带 student_id=本人。
        # 其他学生即使选了同一门课，也不会出现在这个结果集中；
        # 私有性由 SQL 条件保证，而不是靠模板里判断后隐藏。
        notes = query("""
        SELECT note_id, title, content, created_at, updated_at
        FROM student_note WHERE student_id = %s AND course_id = %s
        ORDER BY updated_at DESC
        """, (u[0], course_id))
        # 学生自己上传的私有学习资料：同时限定 course_id、uploader_id 和有效状态。
        # uploader_id=本人 是私有隔离的关键条件，他人上传的资料不会被查出来。
        # 与笔记一致，退课后仍可查看和管理（问答也仍能检索到），只是不能再上传新的。
        my_materials = query("""
        SELECT material_id, title, description, file_type, file_size, created_at
        FROM student_material
        WHERE course_id = %s AND uploader_id = %s AND status = 'active'
        ORDER BY created_at DESC
        """, (course_id, u[0]))
    elif owner:
        # 教师备课笔记：只查 teacher_note，并且限定 teacher_id=当前教师。
        # 即使教师负责同一门课，也只能看到自己写的笔记，不共享其他教师的私人内容。
        notes = query("""
        SELECT note_id, title, content, created_at, updated_at
        FROM teacher_note WHERE teacher_id = %s AND course_id = %s
        ORDER BY updated_at DESC
        """, (u[0], course_id))
    note_kind = "teacher" if u[1] == "teacher" else "student"
    enroll_count = query("SELECT COUNT(*) FROM enrollment WHERE course_id=%s",
                         (course_id,), fetch="one")[0]
    # 选课学生名单只给授课教师看：
    #   - owner=True 才执行这段查询，学生请求不会拿到名单数据；
    #   - 这里是页面首屏渲染用的名单，后续自动刷新走下面的 roster API；
    #   - 学生之间互相不可见，教师也只能看到自己课程的名单。
    roster = []
    if owner:
        roster = query("""
        SELECT a.username, a.username, a.real_name, e.enrolled_at
        FROM enrollment e JOIN account a ON e.student_id = a.username
        WHERE e.course_id = %s
        ORDER BY e.enrolled_at
        """, (course_id,))
    return render_template("course_detail.html", user=u, course=course,
                           materials=materials, notes=notes, enroll_count=enroll_count,
                           owner=owner, can_view_materials=can_view_materials,
                           enrolled=enrolled, kw=kw, ftype=ftype, note_kind=note_kind,
                           my_materials=my_materials, roster=roster)


@app.route("/api/courses/<int:course_id>/roster")
@login_required
def course_roster_api(course_id):
    """教师轮询选课名单的 JSON 接口（仅本人课程）。

    权限判断放在返回数据之前：
      - 只有 role='teacher' 且 is_my_course() 为真才继续；
      - 其他角色、或其他教师的课程直接 abort(403)，不返回任何名单；
      - 因此学生即使手动输入接口地址，也拿不到教师端名单数据。
    """
    u = current_user()
    if u[1] != "teacher" or not is_my_course(course_id, u[0]):
        abort(403)
    rows = query("""
    SELECT a.username, a.username, a.real_name, e.enrolled_at
    FROM enrollment e JOIN account a ON e.student_id = a.username
    WHERE e.course_id = %s
    ORDER BY e.enrolled_at
    """, (course_id,))
    cap = query("SELECT capacity FROM course WHERE course_id=%s",
                (course_id,), fetch="one")[0]
    students = []
    for r in rows:
        at = r[3]
        if hasattr(at, "strftime"):
            at = at.strftime("%Y-%m-%d %H:%M")
        else:
            at = str(at)
        students.append({"student_id": r[0], "username": r[1],
                         "real_name": r[2], "enrolled_at": at})
    return jsonify({"course_id": course_id, "capacity": cap,
                    "count": len(students), "students": students})


# ---- P3: 教学资料 (教师) + 个人笔记 (学生) ----
# 项目根目录：所有相对路径的基准，后续上传目录、模板路径都从这里拼。
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# 资料文件的落盘位置（PDF / PPT / DOCX 等二进制文件）。
# 数据库里只存相对路径 string，方便整个项目拷贝后路径仍有效。
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
# 允许上传的文件扩展名白名单：课程资料常见格式，拒绝可执行脚本和其他可被滥用的类型。
ALLOWED_EXT = {"pdf", "doc", "docx", "txt", "md", "ppt", "pptx"}
# 单个文件大小上限 20MB。服务端校验配合请求体 413 异常处理器，
# 避免大文件把内存吃满或拖慢磁盘 IO。
MAX_FILE_SIZE = 20 * 1024 * 1024

# 资料 / 笔记按角色分表后，URL 里必须带上 kind（"teacher" / "student"）
# 才能唯一定位到对应的物理表；否则 "materials/1" 无法判断是教师资料还是学生私有资料。
# 下面两个字典就是 kind → 表名的白名单映射。
MATERIAL_KIND_TABLE = {"teacher": "teacher_material", "student": "student_material"}
NOTE_KIND_TABLE = {"teacher": "teacher_note", "student": "student_note"}


def _material_table(kind):
    """把 URL 中的 kind（"teacher" / "student"）映射到资料物理表名。

    为什么用字典而不是直接字符串拼接？
      - URL 里的 kind 可以被任意客户端修改；
      - 这里先通过字典 get() 校验，非法值返回 None → 404，
        这样既防止被拼进 SQL，也明确告诉用户“资源类型不存在”。
    返回值固定是 "teacher_material" 或 "student_material" 之一。
    """
    table = MATERIAL_KIND_TABLE.get(kind)
    if table is None:
        # URL 段不是 teacher / student 时直接 404，而不是 500 或继续执行。
        abort(404)
    return table


def _note_table(kind):
    """笔记表的 kind → 表名映射，逻辑与 _material_table 完全对称。

    调用方同样只期望 "teacher_note" 或 "student_note"，
    非法值一律 404。
    """
    table = NOTE_KIND_TABLE.get(kind)
    if table is None:
        abort(404)
    return table


def _ext_of(filename):
    """提取文件名的小写扩展名。没有扩展名时返回空串。

    用 rsplit(".", 1) 而不是 split(".") 是为了正确处理
    "a.b.tar.gz" 这类多段扩展名，只取最后一段 "gz"。
    结果转小写是为了和 ALLOWED_EXT（全小写集合）做成员判断时统一口径。
    """
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


@app.route("/courses/<int:course_id>/materials/upload", methods=["POST"])
@login_required
def material_upload(course_id):
    """上传教学资料：教师传课程公共资料，学生传自己的私有学习资料。

    落到哪张表完全由服务端角色决定，客户端改表单参数也换不了表：
      - 教师 → teacher_material（课程公共资料，选课学生可见）；
      - 学生 → student_material（个人私有资料，只有上传者本人可见）。
    上传前依次校验课程归属 / 有效选课、文件类型白名单、文件大小；
    文件写盘成功后才写数据库，写库失败会删除已保存的文件，避免孤儿文件。
    """
    u = current_user()
    # 表名由服务端按角色和归属决定，不能由请求参数指定：
    #   - 教师必须先通过 is_my_course()，只能给自己负责的课程上传；
    #   - 学生必须先通过 is_enrolled()，没选课不能上传该课资料；
    #   - kind 同时用于后续索引重建（teacher_material / student_material）。
    if u[1] == "teacher":
        if not is_my_course(course_id, u[0]):
            abort(403)
        kind, table = "teacher", "teacher_material"
    else:
        if not is_enrolled(course_id, u[0]):
            abort(403)
        kind, table = "student", "student_material"

    f = request.files.get("file")
    title = request.form.get("title", "").strip()
    desc = request.form.get("description", "").strip()

    if f is None or not f.filename:
        flash("请选择要上传的文件", "warning")
        return redirect(url_for("course_detail", course_id=course_id))

    # 文件类型白名单校验：只允许课程资料常见格式，避免上传可执行文件。
    # 同时前端 accept 只是体验优化，真正的拦截在服务端这里。
    ext = _ext_of(f.filename)
    if ext not in ALLOWED_EXT:
        flash(f"不支持的文件类型 .{ext}，仅允许 {', '.join(sorted(ALLOWED_EXT))}", "danger")
        return redirect(url_for("course_detail", course_id=course_id))

    # 文件大小校验：空文件和超过 20MB 的文件都拒绝入库，
    # 413 全局异常处理还会兜住超过请求体上限的情况。
    f.seek(0, os.SEEK_END)
    size = f.tell()
    f.seek(0)
    if size == 0:
        flash("文件内容为空", "danger")
        return redirect(url_for("course_detail", course_id=course_id))
    if size > MAX_FILE_SIZE:
        flash("文件超过 20MB 上限", "danger")
        return redirect(url_for("course_detail", course_id=course_id))

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    stored = f"{uuid.uuid4().hex}.{ext}"
    abs_path = os.path.join(UPLOAD_DIR, stored)
    rel_path = os.path.relpath(abs_path, BASE_DIR)
    try:
        # 先保存文件到 uploads 目录，再用 uuid 生成不冲突的存储名；
        # 数据库里保存相对路径，便于项目整体迁移。
        f.save(abs_path)
        mid = execute_and_lastid(f"""
            INSERT INTO {table}
                (course_id, uploader_id, title, description, file_path,
                 file_type, file_size, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'active')
        """, (course_id, u[0], title or f.filename, desc, rel_path, ext, size))
    except Exception as e:
        # 写库失败时删除刚保存的文件，避免磁盘上留下没有业务记录的孤儿文件。
        if os.path.exists(abs_path):
            os.remove(abs_path)
        flash(f"上传失败: {e}", "danger")
        return redirect(url_for("course_detail", course_id=course_id))

    # 入库成功后立即建立检索分块：资料内容 / 标题进入 doc_chunk 和 chunk_term，
    # 这样 RAG 问答能马上检索到新资料。索引失败不阻断上传，由 _try_index 兜底。
    _try_index(rag_index.reindex_material, mid, kind)   # P4: 上传成功即建索引
    flash("资料上传成功", "success")
    return redirect(url_for("course_detail", course_id=course_id))


@app.route("/materials/<kind>/<int:material_id>/delete", methods=["POST"])
@login_required
def material_delete(kind, material_id):
    """软删除资料：只把 status 改为 deleted，文件保留在磁盘上。

    权限检查顺序：
      1. 资料必须存在且当前为 active，否则 404；
      2. 上传者必须等于当前用户，否则 403；
      3. 教师还必须是自己负责的课程；学生私有资料只看上传者，退课后仍可删除。
    删除后同步清理 doc_chunk 分块，避免已删除内容继续被 RAG 检索；
    检索 SQL 里的来源存活条件还会做第二层兜底。
    """
    table = _material_table(kind)
    u = current_user()
    m = query(f"SELECT material_id, course_id, uploader_id FROM {table} "
              f"WHERE material_id=%s AND status='active'", (material_id,), fetch="one")
    if m is None:
        abort(404)
    if m[2] != u[0]:
        # 只允许上传者本人删除；学生之间的私有资料互相不可操作。
        abort(403)
    if kind == "teacher" and not is_my_course(m[1], u[0]):
        # 教师即使知道 material_id，也不能删除其他教师课程下的资料。
        abort(403)
    # 软删除：保留行和文件，只改状态与删除时间，便于审计与误删恢复。
    execute(f"UPDATE {table} SET status='deleted', deleted_at=CURRENT_TIMESTAMP "
            f"WHERE material_id=%s", (material_id,))
    # 同步失效对应的知识分块：先删 chunk_term，再删 doc_chunk，
    # 保证删除后的资料不会继续出现在 RAG 检索候选集中。
    _try_index(rag_index.delete_chunks, f"{kind}_material", material_id)  # P4: 失效 chunk
    flash("资料已删除", "info")
    return redirect(url_for("course_detail", course_id=m[1]))


@app.route("/materials/<kind>/<int:material_id>/edit", methods=["GET", "POST"])
@login_required
def material_edit(kind, material_id):
    """修改资料标题与简介（教师改自己课程的，学生改自己上传的私有资料）。

    与删除共用同一套归属校验：先 404 判断资源是否存在，再 403 判断上传者
    和教师的课程归属。标题和简介会参与检索，因此修改成功后需要重建分块。
    """
    table = _material_table(kind)
    u = current_user()
    m = query(f"SELECT material_id, course_id, uploader_id, title, description "
              f"FROM {table} WHERE material_id=%s AND status='active'",
              (material_id,), fetch="one")
    if m is None:
        abort(404)
    if m[2] != u[0]:
        abort(403)
    if kind == "teacher" and not is_my_course(m[1], u[0]):
        abort(403)
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        if not title:
            flash("资料标题不能为空", "warning")
        else:
            execute(f"UPDATE {table} SET title=%s, description=%s WHERE material_id=%s",
                    (title, description, material_id))
            _try_index(rag_index.reindex_material, material_id, kind)  # 标题参与索引, 需重建
            flash("资料信息已更新", "success")
            return redirect(url_for("course_detail", course_id=m[1]))
    return render_template("material_edit.html", user=u, material=m, kind=kind)


@app.route("/materials/<kind>/<int:material_id>/download")
@login_required
def material_download(kind, material_id):
    """下载资料前的权限校验。

    学生私有资料：只有上传者本人能下载（退课后仍可），其他人一律 403。
    教师公共资料：学生必须仍在选该课；教师只能下载自己负责课程下的资料。
    """
    table = _material_table(kind)
    u = current_user()
    m = query(f"SELECT material_id, course_id, file_path, status, uploader_id "
              f"FROM {table} WHERE material_id=%s", (material_id,), fetch="one")
    if m is None or m[3] != "active":
        abort(404)
    if kind == "student":
        if m[4] != u[0]:
            abort(403)                   # 学生私有学习资料, 他人不可下载
    elif u[1] == "student":
        if not is_enrolled(m[1], u[0]):
            abort(403)
    else:
        if not is_my_course(m[1], u[0]):
            abort(403)

    abs_path = m[2] if os.path.isabs(m[2]) else os.path.join(BASE_DIR, m[2])
    if not os.path.exists(abs_path):
        abort(404)
    return send_file(abs_path, as_attachment=True)


@app.route("/courses/<int:course_id>/notes", methods=["POST"])
@login_required
def note_create(course_id):
    """新建课程笔记：教师写备课笔记，学生写个人学习笔记。

    落表规则与资料一致，由服务端角色决定：
      - 教师 → teacher_note，必须是自己负责的课程；
      - 学生 → student_note，必须是已选课程。
    笔记默认私有，只对作者本人可见，并立即建立检索分块供本人 RAG 使用。
    """
    u = current_user()
    if u[1] == "teacher":
        if not is_my_course(course_id, u[0]):
            abort(403)                    # 只能给自己的课写备课笔记
        kind, table, owner_col = "teacher", "teacher_note", "teacher_id"
    else:
        if not is_enrolled(course_id, u[0]):
            abort(403)                    # 没选课不能写该课笔记
        kind, table, owner_col = "student", "student_note", "student_id"
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    if not title or not content:
        flash("标题和内容都不能为空", "warning")
        return redirect(url_for("course_detail", course_id=course_id))
    nid = execute_and_lastid(
        f"INSERT INTO {table} ({owner_col}, course_id, title, content) "
        f"VALUES (%s, %s, %s, %s)", (u[0], course_id, title, content))
    _try_index(rag_index.reindex_note, nid, kind)   # P4: 新建笔记即建索引
    flash("笔记已保存", "success")
    return redirect(url_for("course_detail", course_id=course_id))


@app.route("/notes/<kind>/<int:note_id>/edit", methods=["POST"])
@login_required
def note_edit(kind, note_id):
    """编辑笔记：先按主键查记录，再校验作者是否当前用户。

    这里不依赖前端隐藏编辑按钮：即使手动构造 POST 请求，
    只要 note 的 teacher_id / student_id 不是本人，就直接 403。
    标题或正文修改后重建该笔记的分块，保证检索内容与页面一致。
    """
    table = _note_table(kind)
    owner_col = "teacher_id" if kind == "teacher" else "student_id"
    u = current_user()
    # 笔记只按主键定位，不先按作者过滤，以便区分“不存在（404）”和“无权限（403）”。
    n = query(f"SELECT note_id, {owner_col}, course_id FROM {table} WHERE note_id=%s",
              (note_id,), fetch="one")
    if n is None:
        abort(404)
    if n[1] != u[0]:
        # 归属校验放在服务端：他人笔记即使猜中 note_id 也不能修改。
        abort(403)                        # 服务端校验归属, 不依赖前端隐藏按钮
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    if not title or not content:
        flash("标题和内容都不能为空", "warning")
    else:
        execute(f"UPDATE {table} SET title=%s, content=%s WHERE note_id=%s",
                (title, content, note_id))
        _try_index(rag_index.reindex_note, note_id, kind)   # P4: 编辑即重建索引
        flash("笔记已更新", "success")
    return redirect(url_for("course_detail", course_id=n[2]))


@app.route("/notes/<kind>/<int:note_id>/delete", methods=["POST"])
@login_required
def note_delete(kind, note_id):
    """删除笔记：校验作者本人后物理删除，并同步清理检索分块。

    笔记是纯私有内容，删除采用物理删除；与资料不同，笔记没有需要保留的
    外部业务引用。删除后对应的 doc_chunk 一并清理，避免继续被本人检索到。
    """
    table = _note_table(kind)
    owner_col = "teacher_id" if kind == "teacher" else "student_id"
    u = current_user()
    n = query(f"SELECT note_id, {owner_col}, course_id FROM {table} WHERE note_id=%s",
              (note_id,), fetch="one")
    if n is None:
        abort(404)
    if n[1] != u[0]:
        # 只能删除自己写的笔记，他人的私有内容不可见也不可操作。
        abort(403)
    # 物理删除笔记行，再按来源类型 + note_id 清理对应分块。
    execute(f"DELETE FROM {table} WHERE note_id=%s", (note_id,))
    _try_index(rag_index.delete_chunks, f"{kind}_note", note_id)   # P4: 删除即清 chunk
    flash("笔记已删除", "info")
    return redirect(url_for("course_detail", course_id=n[2]))


# ---- P5: RAG 智能问答 ----
ASK_TOP_K = 4
MODE_LABELS = {
    "hybrid": "门控混合（关键词置信度路由 + 语义兜底）",
    "vector": "纯向量检索（多语言模型）",
    "bm25": "纯关键词检索（BM25）",
    "rrf": "朴素 RRF 融合（对照）",
}


def _source_kind_label(source_type):
    """把 doc_chunk.source_type 翻译成界面上的来源口径."""
    return {
        "teacher_material": "课程公共资料",
        "student_material": "我的私有资料",
        "student_note": "我的笔记",
        "teacher_note": "我的备课笔记",
    }.get(source_type, "未知来源")


def _citation_course(source_type, source_id):
    """历史引用没快照课程名, 按来源表反查; 来源已删除时返回占位符."""
    prefix = source_type.split("_")[0]
    if source_type.endswith("_material"):
        table, key = MATERIAL_KIND_TABLE.get(prefix), "material_id"
    else:
        table, key = NOTE_KIND_TABLE.get(prefix), "note_id"
    if table is None:
        return "—"
    row = query(f"SELECT course_id FROM {table} WHERE {key}=%s",
                (source_id,), fetch="one")
    if row is None:
        return "—"
    crow = query("SELECT name FROM course WHERE course_id=%s", (row[0],), fetch="one")
    return crow[0] if crow else "—"


def _recent_questions(username, limit=10):
    """最近 N 条提问 (问答页与历史回看页共用)."""
    return query(
        "SELECT q.qa_id, q.question, q.created_at, "
        "(SELECT COUNT(*) FROM qa_citation c WHERE c.qa_id = q.qa_id) AS n_cite "
        "FROM qa_log q WHERE q.asker_id = %s "
        f"ORDER BY q.qa_id DESC LIMIT {int(limit)}", (username,))


def _rag_scope_stats(u):
    """权限审计：统计当前用户在 SQL 层可检索的范围，以及被排除的数据量。

    这些数字不是装饰，而是权限下推的现场证据：
      - materials / notes / chunks：当前用户有权进入候选集的数量；
      - ex_notes / ex_chunks：同一批课程中，属于他人的私有笔记与分块数量；
      - desc：用一句话说明当前角色的检索范围。
    统计与真正检索使用同一套权限条件，所以页面上的“可检索 / 被排除”
    能和 RAG 的 WHERE 条件对应起来。
    """
    uid, role = u[0], u[1]
    if role == "student":
        enrolled = ("SELECT course_id FROM enrollment "
                    "WHERE student_id=%s")
        mats = query(
            "SELECT COUNT(*) FROM teacher_material WHERE status='active' "
            "AND course_id IN (" + enrolled + ")",
            (uid,), fetch="one")[0]
        mats += query("SELECT COUNT(*) FROM student_material WHERE status='active' "
                      "AND uploader_id=%s", (uid,), fetch="one")[0]
        notes = query("SELECT COUNT(*) FROM student_note WHERE student_id=%s",
                      (uid,), fetch="one")[0]
        chunks = query(
            "SELECT COUNT(*) FROM doc_chunk WHERE "
            "(course_id IN (" + enrolled + ") AND visibility='course') "
            "OR (owner_id=%s AND visibility='private')",
            (uid, uid), fetch="one")[0]
        ex_notes = query(
            "SELECT COUNT(*) FROM student_note WHERE student_id<>%s "
            "AND course_id IN (" + enrolled + ")",
            (uid, uid), fetch="one")[0]
        ex_chunks = query(
            "SELECT COUNT(*) FROM doc_chunk WHERE visibility='private' "
            "AND owner_id<>%s AND course_id IN (" + enrolled + ")",
            (uid, uid), fetch="one")[0]
        desc = "已选课程的教师公共资料 ∪ 我的私有资料 ∪ 我的个人笔记"
    else:
        mine = "SELECT course_id FROM course WHERE teacher_id=%s"
        mats = query(
            "SELECT COUNT(*) FROM teacher_material WHERE status='active' "
            "AND course_id IN (" + mine + ")",
            (uid,), fetch="one")[0]
        notes = query("SELECT COUNT(*) FROM teacher_note WHERE teacher_id=%s",
                      (uid,), fetch="one")[0]
        chunks = query(
            "SELECT COUNT(*) FROM doc_chunk WHERE "
            "(visibility='course' AND course_id IN (" + mine + ")) "
            "OR (owner_id=%s AND visibility='private')",
            (uid, uid), fetch="one")[0]
        ex_notes = query("SELECT COUNT(*) FROM student_note "
                         "WHERE course_id IN (" + mine + ")",
                         (uid,), fetch="one")[0]
        ex_chunks = query(
            "SELECT COUNT(*) FROM doc_chunk WHERE visibility='private' "
            "AND owner_id<>%s AND course_id IN (" + mine + ")",
            (uid, uid), fetch="one")[0]
        desc = "我负责课程的教师公共资料 ∪ 我的备课笔记（学生私有内容不可检索）"
    return {"materials": mats, "notes": notes, "chunks": chunks,
            "ex_notes": ex_notes, "ex_chunks": ex_chunks, "desc": desc}


@app.route("/ask", methods=["GET", "POST"])
@login_required
def ask():
    """RAG 问答主流程：权限内检索 → 组装上下文 → 生成回答 → 问答与引用落库。

    四个阶段对应的验收点：
      1. 检索：权限条件与来源存活条件直接写进 SQL WHERE，
         未授权或已删除的资料不会进入 Python 内存；
      2. 上下文：只为命中的片段补充标题、课程名和来源类型，
         这些片段全部来自上一步已过滤的结果；
      3. 生成：有 API Key 调大模型；无 Key 或调用失败时降级为检索摘要；
      4. 落库：qa_log 与 qa_citation 在同一个事务中写入，
         引用保存“来源类型 + 来源 ID + 块序号 + 文本快照”，
         即使以后索引重建，历史回答仍能追溯当时的依据。
    """
    u = current_user()
    scope = _rag_scope_stats(u)
    question = ""
    result = None
    mode = request.form.get("mode", "hybrid")
    if mode not in MODE_LABELS:
        mode = "hybrid"

    if request.method == "POST":
        question = request.form.get("question", "").strip()
        if not question:
            flash("请输入问题", "warning")
        else:
            # 1) 检索：把当前用户身份传进去，权限过滤、来源存活过滤、
            #    向量距离排序或 BM25 打分都在 rag_index 内部的 SQL 中完成。
            #    retrieval 记录实际走了哪个分支、置信度和阈值，供页面“检索审计”展示。
            hits, retrieval = rag_index.retrieve_with_meta(
                u, question, top_k=ASK_TOP_K, mode=mode)

            # 2) 组装上下文：hits 已经过 SQL 权限过滤，因此这里不会出现
            #    其他学生的私有笔记或未选课程的教师资料。
            #    每个片段补充来源标题、课程名和中文来源标签，供回答和引用展示。
            contexts = []
            for i, h in enumerate(hits, 1):
                st, sid, ci, content, owner, cid, vis, chunk_id = h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7]
                title = rag_index.get_source_title(st, sid)
                crow = query("SELECT name FROM course WHERE course_id=%s", (cid,), fetch="one")
                contexts.append({
                    "no": i,
                    "chunk_id": chunk_id,
                    "chunk_index": ci,
                    "source_type": st,
                    "source_id": sid,
                    "course_id": cid,
                    "course": crow[0] if crow else "未知课程",
                    "kind": _source_kind_label(st),
                    "title": title,
                    "content": content,
                    "visibility": vis,
                    "score": h[8] if len(h) > 8 else None,
                    "distance": h[9] if len(h) > 9 else None,
                })

            # 3) 生成回答：llm.answer 内部判断是否有可用 Key，
            #    有 Key 时把上下文拼成提示词调用模型；无 Key 或调用失败时，
            #    直接基于检索片段生成摘要，保证课堂离线环境也能完整演示链路。
            answer_text, used_llm = llm.answer(question, contexts)

            # 4) 落库：问答日志和引用必须一起成功或一起失败。
            #    先写 qa_log 拿到自增 qa_id，再按 qa_id 写每条 qa_citation；
            #    如果中途失败，qa_log 也会回滚，不会留下“有答案但没有引用”的记录。
            with get_conn() as conn:
                cur = conn.cursor()
                cur.execute("BEGIN")
                try:
                    # 先写问答主记录：asker_id 绑定当前登录账号，
                    # 以后“我的提问”只能按 asker_id 查到本人的历史。
                    cur.execute(_fmt(
                        "INSERT INTO qa_log (asker_id, question, answer) VALUES (%s, %s, %s)",
                        (u[0], question, answer_text)))
                    cur.execute("SELECT LAST_INSERT_ID()")
                    qa_id = cur.fetchone()[0]
                    # 每条引用保存“来源类型 + 来源 ID + 块序号 + chunk_id + 文本快照”：
                    #   - 前四项用于回到原资料或原片段；
                    #   - content_snippet 保存当时的片段文本，即使之后资料被修改、
                    #     索引被重建甚至原分块被删除，历史回答仍能展示当时的依据。
                    for c in contexts:
                        snippet = (c["content"] or "").replace("\n", " ")[:180]
                        cur.execute(_fmt(
                            "INSERT INTO qa_citation "
                            "(qa_id, source_type, source_id, chunk_index, chunk_id, content_snippet) "
                            "VALUES (%s, %s, %s, %s, %s, %s)",
                            (qa_id, c["source_type"], c["source_id"],
                             c["chunk_index"], c["chunk_id"], snippet)))
                    cur.execute("COMMIT")
                except Exception:
                    # 任一引用写入失败都整体回滚：不会出现问答主记录存在、
                    # 但引用缺失或不完整的“半成品”历史。
                    cur.execute("ROLLBACK")
                    raise

            result = {
                "qa_id": qa_id,
                "answer": answer_text,
                "used_llm": used_llm,
                "contexts": contexts,
                "mode": mode,
                "mode_label": MODE_LABELS[mode],
                "retrieval": retrieval,
            }

    history = _recent_questions(u[0])
    return render_template("ask.html", user=u, question=question,
                           result=result, history=history, scope=scope,
                           mode=mode, mode_labels=MODE_LABELS,
                           llm_ready=llm.is_available())


@app.route("/ask/<int:qa_id>")
@login_required
def ask_detail(qa_id):
    """回看历史提问: 只能看自己的记录, 答案与引用都取 qa_log / qa_citation 快照."""
    u = current_user()
    row = query("SELECT qa_id, question, answer, created_at FROM qa_log "
                "WHERE qa_id=%s AND asker_id=%s", (qa_id, u[0]), fetch="one")
    if row is None:
        abort(404)              # 他人提问一律 404, 不暴露记录是否存在

    # 引用按快照展示: 即使来源被删除或索引重建, 当时的回答与片段仍可追溯
    cites = query(
        "SELECT source_type, source_id, chunk_index, chunk_id, content_snippet "
        "FROM qa_citation WHERE qa_id=%s ORDER BY source_type, source_id, chunk_index",
        (qa_id,))
    contexts = []
    for i, c in enumerate(cites, 1):
        st, sid, ci, chunk_id = c[0], c[1], c[2], c[3]
        # chunk_id 只是软关联: 索引重建后可能已指向别的分块, 三元组对不上就不给跳转
        if chunk_id is not None:
            alive = query(
                "SELECT chunk_id FROM doc_chunk WHERE chunk_id=%s AND source_type=%s "
                "AND source_id=%s AND chunk_index=%s",
                (chunk_id, st, sid, ci), fetch="one")
            chunk_id = chunk_id if alive else None
        contexts.append({
            "no": i,
            "chunk_id": chunk_id,     # 可能为空 (索引重建过), 模板里判空再给跳转
            "chunk_index": ci,
            "source_type": st,
            "source_id": sid,
            "course": _citation_course(st, sid),
            "kind": _source_kind_label(st),
            "title": rag_index.get_source_title(st, sid),
            "content": c[4] or "",
            "score": None,
            "distance": None,
        })

    result = {
        "qa_id": row[0],
        "question": row[1],
        "answer": row[2],
        "created_at": row[3],
        "used_llm": None,
        "contexts": contexts,
        "mode": None,
        "mode_label": None,
        "retrieval": None,        # 历史记录没有当次检索解释, 模板里略过审计块
        "history_view": True,
    }
    return render_template("ask.html", user=u, question=row[1],
                           result=result, history=_recent_questions(u[0]),
                           scope=_rag_scope_stats(u), mode="hybrid",
                           mode_labels=MODE_LABELS, llm_ready=llm.is_available())


@app.route("/evidence/<int:chunk_id>")
@login_required
def evidence(chunk_id):
    """引用溯源页: 展示片段原文及同来源邻接片段, 权限内才可访问."""
    u = current_user()
    ctx = rag_index.get_chunk_context(u, chunk_id)
    if ctx is None:
        abort(404)
    st, sid, ci = ctx["row"][0], ctx["row"][1], ctx["row"][2]
    title = rag_index.get_source_title(st, sid)
    cname = query("SELECT name FROM course WHERE course_id=%s",
                  (ctx["row"][5],), fetch="one")
    src = None
    material_kind = None
    if st in ("teacher_material", "student_material"):
        material_kind = st.split("_")[0]
        src = query(f"SELECT material_id, file_path FROM {MATERIAL_KIND_TABLE[material_kind]} "
                    f"WHERE material_id=%s", (sid,), fetch="one")
    else:
        src = query(f"SELECT note_id, course_id FROM {NOTE_KIND_TABLE[st.split('_')[0]]} "
                    f"WHERE note_id=%s", (sid,), fetch="one")
    return render_template("evidence.html", user=u, ctx=ctx, title=title,
                           course=cname[0] if cname else "",
                           chunk_index=ci, source_type=st,
                           material_kind=material_kind,
                           source_id=sid, src=src)


# ---- 学情分析 (教师端, 由 qa_log + qa_citation 实时聚合) ----
@app.route("/analytics")
@login_required
@role_required("teacher")
def teacher_analytics():
    u = current_user()
    data = analytics.teacher_dashboard(u[0])
    return render_template("analytics.html", user=u, d=data)


# ---- 个人信息 ----
@app.route("/profile")
@login_required
def profile():
    u = current_user()
    me = query("""
    SELECT username, real_name, role, email, created_at, department
    FROM account WHERE username=%s
    """, (u[0],), fetch="one")
    if me[2] == "teacher":
        stats = {
            "课程数": query("SELECT COUNT(*) FROM course WHERE teacher_id=%s", (u[0],), fetch="one")[0],
            "资料数": query("""
                SELECT COUNT(*) FROM teacher_material m JOIN course c ON m.course_id=c.course_id
                WHERE c.teacher_id=%s AND m.status='active'
            """, (u[0],), fetch="one")[0],
            "备课笔记": query("SELECT COUNT(*) FROM teacher_note WHERE teacher_id=%s",
                          (u[0],), fetch="one")[0],
        }
    else:
        # 累计学分直接读 student 表的缓存列, 不再现场 SUM
        tc = query("SELECT total_credits FROM student WHERE username=%s",
                   (u[0],), fetch="one")
        stats = {
            # 与首页"在修课程"、累计学分同口径: 只算 active 课程
            "已选课程": query("SELECT COUNT(*) FROM enrollment e "
                         "JOIN course c ON c.course_id=e.course_id "
                         "WHERE e.student_id=%s AND c.status='active'",
                         (u[0],), fetch="one")[0],
            "累计学分": tc[0] if tc else 0,
            "我的笔记": query("SELECT COUNT(*) FROM student_note WHERE student_id=%s",
                          (u[0],), fetch="one")[0],
            "提问次数": query("SELECT COUNT(*) FROM qa_log WHERE asker_id=%s", (u[0],), fetch="one")[0],
        }
    return render_template("profile.html", user=u, me=me, stats=stats)


@app.route("/profile/password", methods=["POST"])
@login_required
def profile_password():
    u = current_user()
    old = request.form.get("old_password", "")
    new = request.form.get("new_password", "")
    me = query("SELECT password_hash FROM account WHERE username=%s", (u[0],), fetch="one")
    if not check_password_hash(me[0], old):
        flash("原密码错误", "danger")
    elif len(new) < 6:
        flash("新密码至少 6 位", "warning")
    else:
        execute("UPDATE account SET password_hash=%s WHERE username=%s",
                (generate_password_hash(new), u[0]))
        flash("密码修改成功", "success")
    return redirect(url_for("profile"))


# ---- 404 / 403 ----
@app.errorhandler(404)
def nf(e):
    return render_template("error.html", code=404, msg="页面不存在"), 404


@app.errorhandler(403)
def forbidden(e):
    return render_template("error.html", code=403, msg="无权访问"), 403


@app.errorhandler(413)
def too_large(e):
    return render_template("error.html", code=413, msg="上传内容超过 20MB 上限"), 413


@app.errorhandler(500)
def srverr(e):
    return render_template("error.html", code=500, msg="服务器内部错误"), 500


if __name__ == "__main__":
    # 启动前确保数据库已初始化
    try:
        seekdb_db.init()
        test_conn = seekdb.connect(database=DB_NAME, autocommit=True)
        test_conn.cursor().execute("SELECT 1")
        test_conn.close()
        print(f"[app.py] SeekDB 已连到 {DB_NAME}")
        # 旧库兼容: 确保 enroll_log 表存在 (新库由 schema.sql 建好, 旧库自动补建).
        ensure_enroll_log_table()
        print("[app.py] enroll_log 表就绪")
        # 旧库兼容: 补 account.department / course.open_department 并回填学院。
        ensure_department_columns()
        print("[app.py] 学院字段就绪")
        # 校准旧版本遗留的学分缓存偏差 (课程关闭/取消时未同步)。
        print(f"[app.py] 学分缓存已校准, 修正 {sync_total_credits()} 人")
    except Exception as e:
        print(f"[app.py] 数据库未就绪? 请先运行 init_db.py. 错误: {e}")
        sys.exit(1)
    # 嵌入式 SeekDB 只有干净 close 才落盘, 这里用 try/finally 兜底,
    # 配合 db.py 的 atexit + SIGTERM 处理器, 确保退出时写回数据.
    try:
        app.run(host="0.0.0.0", port=5000, debug=False)
    finally:
        seekdb_db.close()
        print("[app.py] SeekDB 实例已关闭, 数据已落盘")
