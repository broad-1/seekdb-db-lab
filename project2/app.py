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
import os, sys, uuid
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
    约定: %s 替换, 字符串自动加单引号, 数字直接输出."""
    result = []
    i = 0
    p = 0
    while i < len(sql):
        if sql[i:i+2] == "%s":
            val = params[p]
            if isinstance(val, str):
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


# ---- Flask App ----
app = Flask(__name__)
app.secret_key = os.getenv("APP_SECRET_KEY", "seekdb-course-lab2025")
app.config["MAX_CREDITS_PER_SEMESTER"] = Decimal(
    os.getenv("MAX_CREDITS_PER_SEMESTER", "20"))
# 请求体上限: 比业务上限(20MB)多留 2MB 给 multipart 开销, 防止超大请求先落盘
app.config["MAX_CONTENT_LENGTH"] = 22 * 1024 * 1024


def login_required(f):
    @wraps(f)
    def wrap(*a, **kw):
        if "user_id" not in session:
            flash("请先登录", "warning")
            return redirect(url_for("login", next=request.path))
        return f(*a, **kw)
    return wrap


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
    if "user_id" not in session:
        return None
    return query("SELECT user_id, username, role, real_name FROM user WHERE user_id=%s",
                 (session["user_id"],), fetch="one")


def is_my_course(course_id, teacher_id):
    """课程是否归该教师所有."""
    return query("SELECT course_id FROM course WHERE course_id=%s AND teacher_id=%s",
                 (course_id, teacher_id), fetch="one") is not None


def is_enrolled(course_id, student_id):
    """学生是否在选该课 (active)."""
    return query("SELECT enrollment_id FROM enrollment "
                 "WHERE student_id=%s AND course_id=%s AND status='active'",
                 (student_id, course_id), fetch="one") is not None


# ---- 登录 / 登出 ----
def _login_view(portal=None):
    """学生 / 教师共用同一套认证, portal 只决定入口页面的文案与样式."""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        row = query("SELECT user_id, username, password_hash, role, real_name "
                    "FROM user WHERE username=%s", (username,), fetch="one")
        if row is None:
            flash("账号或密码错误", "danger")
        elif not check_password_hash(row[2], password):
            flash("账号或密码错误", "danger")
        else:
            session.clear()
            session.update(user_id=row[0], username=row[1], role=row[3], real_name=row[4])
            flash(f"欢迎, {row[4]}!", "success")
            nxt = (request.args.get("next") or request.form.get("next") or "").strip()
            # 只允许站内相对路径, 防开放重定向
            if not nxt.startswith("/") or nxt.startswith("//"):
                nxt = url_for("home")
            return redirect(nxt)
    stats = query(
        "SELECT (SELECT COUNT(*) FROM course WHERE status='active'), "
        "(SELECT COUNT(*) FROM material WHERE status='active')",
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
    if u[2] == "teacher":
        # 教师: 自己教的课 + 每课选课统计 (支持按课程名筛选)
        sql = """
        SELECT c.course_id, c.name, c.capacity, c.status,
               COUNT(e.enrollment_id) AS enrolled, c.credits
        FROM course c
        LEFT JOIN enrollment e ON c.course_id = e.course_id AND e.status='active'
        WHERE c.teacher_id = %s"""
        params = [u[0]]
        if kw:
            sql += " AND c.name LIKE %s"
            params.append(f"%{kw}%")
        sql += " GROUP BY c.course_id, c.name, c.capacity, c.status, c.credits ORDER BY c.course_id"
        rows = query(sql, tuple(params))
        return render_template("teacher_home.html", user=u, courses=rows, kw=kw)
    else:
        # 学生: 已选课程 + 全部可开课 (未选的, 支持课程/教师/学期/学分筛选)
        sem = request.args.get("semester", "").strip()
        cr = request.args.get("credits", "").strip()
        enrolled = query("""
        SELECT c.course_id, c.name, c.capacity, t.real_name AS teacher,
               e.status AS enroll_status, c.credits, c.semester
        FROM enrollment e
        JOIN course c ON e.course_id = c.course_id
        JOIN user t ON c.teacher_id = t.user_id
        WHERE e.student_id = %s AND c.status = 'active' AND e.status = 'active'
        ORDER BY c.course_id
        """, (u[0],))
        sql = """
        SELECT c.course_id, c.name, c.capacity, t.real_name AS teacher,
               COUNT(e2.enrollment_id) AS enrolled, c.credits, c.semester
        FROM course c
        JOIN user t ON c.teacher_id = t.user_id
        LEFT JOIN enrollment e2 ON c.course_id = e2.course_id AND e2.status='active'
        WHERE c.status='active'
          AND c.course_id NOT IN (
              SELECT course_id FROM enrollment
              WHERE student_id=%s AND status='active'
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
        sql += " GROUP BY c.course_id, c.name, c.capacity, t.real_name, c.credits, c.semester ORDER BY c.course_id"
        open_courses = query(sql, tuple(params))
        semesters = query("SELECT DISTINCT semester FROM course "
                          "WHERE status='active' ORDER BY semester")
        credit_opts = query("SELECT DISTINCT credits FROM course "
                            "WHERE status='active' ORDER BY credits")
        credit_rows = query("""
        SELECT c.semester, COALESCE(SUM(c.credits), 0)
        FROM enrollment e
        JOIN course c ON e.course_id = c.course_id
        WHERE e.student_id = %s AND e.status = 'active' AND c.status = 'active'
        GROUP BY c.semester ORDER BY c.semester
        """, (u[0],))
        credit_usage = {r[0]: Decimal(str(r[1])) for r in credit_rows}
        return render_template("student_home.html", user=u,
                               enrolled=enrolled, open_courses=open_courses, kw=kw,
                               semesters=semesters, credit_opts=credit_opts,
                               credit_usage=credit_usage,
                               credit_limit=app.config["MAX_CREDITS_PER_SEMESTER"],
                               sem=sem, cr=cr)


# ---- 选课 (P2 核心事务) ----
@app.route("/enroll/<int:course_id>", methods=["POST"])
@login_required
@role_required("student")
def enroll(course_id):
    sid = session["user_id"]
    try:
        with get_conn() as conn:
            cur = conn.cursor()
            cur.execute("BEGIN")
            try:
                # 方案B 行锁: 固定顺序"学生行 -> 课程行", 避免两个事务反向加锁死锁.
                # 学生行保护"每学期学分上限", 课程行保护"课程容量".
                cur.execute(
                    f"SELECT user_id FROM user WHERE user_id={sid} FOR UPDATE")
                if cur.fetchone() is None:
                    cur.execute("ROLLBACK")
                    flash("用户不存在", "danger")
                    return redirect(url_for("home"))

                cur.execute(
                    f"SELECT capacity, credits, semester FROM course "
                    f"WHERE course_id={course_id} AND status='active' FOR UPDATE")
                cap_row = cur.fetchone()
                if cap_row is None:
                    cur.execute("ROLLBACK")
                    flash("课程不存在或已关闭", "danger")
                    return redirect(url_for("home"))
                capacity = cap_row[0]
                course_credits = Decimal(str(cap_row[1]))
                semester = cap_row[2]

                cur.execute(
                    f"SELECT enrollment_id, status FROM enrollment "
                    f"WHERE student_id={sid} AND course_id={course_id}")
                existing = cur.fetchone()
                if existing is not None and existing[1] == 'active':
                    cur.execute("ROLLBACK")
                    flash("你已选过该课", "warning")
                    return redirect(url_for("home"))

                cur.execute(
                    f"SELECT COUNT(*) FROM enrollment "
                    f"WHERE course_id={course_id} AND status='active'")
                current = cur.fetchone()[0]
                if current >= capacity:
                    cur.execute("ROLLBACK")
                    flash("该课已满", "danger")
                    return redirect(url_for("home"))

                # 按目标课程所在学期统计 active 选课学分，恰好到上限仍允许
                cur.execute(_fmt("""
                SELECT COALESCE(SUM(c.credits), 0)
                FROM enrollment e
                JOIN course c ON e.course_id = c.course_id
                WHERE e.student_id = %s AND e.status = 'active'
                  AND c.status = 'active' AND c.semester = %s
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

                if existing is not None:
                    # 退课后重新选: 复用原记录 (UNIQUE 约束不允许重复插入)
                    cur.execute(
                        f"UPDATE enrollment SET status='active', dropped_at=NULL "
                        f"WHERE enrollment_id={existing[0]}")
                else:
                    cur.execute(
                        f"INSERT INTO enrollment (student_id, course_id, status) "
                        f"VALUES ({sid}, {course_id}, 'active')")
                cur.execute("COMMIT")
                flash(f"选课成功 (当前选课数 {current+1}/{capacity}，"
                      f"{semester} 学期学分 {after_credits}/{credit_limit})", "success")
            except Exception as e:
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
    sid = session["user_id"]
    try:
        with get_conn() as conn:
            cur = conn.cursor()
            cur.execute("BEGIN")
            try:
                # 与选课共用同一把锁顺序: 学生行 -> 课程行.
                # 学生行保证退课后的学分统计与选课互斥; 课程行保证释放的名额对其他事务可见.
                cur.execute(
                    f"SELECT user_id FROM user WHERE user_id={sid} FOR UPDATE")
                cur.fetchone()
                cur.execute(
                    f"SELECT course_id FROM course WHERE course_id={course_id} FOR UPDATE")
                cur.fetchone()

                cur.execute(
                    f"SELECT enrollment_id FROM enrollment "
                    f"WHERE student_id={sid} AND course_id={course_id} AND status='active'")
                if cur.fetchone() is None:
                    cur.execute("ROLLBACK")
                    flash("未选过该课", "warning")
                    return redirect(url_for("home"))
                cur.execute(
                    f"UPDATE enrollment SET status='dropped', dropped_at=CURRENT_TIMESTAMP "
                    f"WHERE student_id={sid} AND course_id={course_id}")
                cur.execute("COMMIT")
                flash("已退课", "info")
            except Exception as e:
                cur.execute("ROLLBACK")
                raise
    except Exception as e:
        flash(f"退课失败: {e}", "danger")
    return redirect(url_for("home"))


# ============================================================
# P7: 教师课程管理 / 资料修改 / 个人信息 / 条件查询
# ============================================================
@app.route("/courses/new", methods=["GET", "POST"])
@login_required
@role_required("teacher")
def course_new():
    u = current_user()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        capacity = request.form.get("capacity", "").strip()
        credits = request.form.get("credits", "3.0").strip()
        semester = request.form.get("semester", "").strip() or "2025-2026-1"
        if not name:
            flash("课程名称不能为空", "warning")
        else:
            try:
                capacity = int(capacity)
                credits = float(credits)
            except ValueError:
                flash("容量与学分必须是数字", "warning")
            else:
                if not (0 < capacity <= 500):
                    flash("容量需在 1-500 之间", "warning")
                elif not (0 < credits <= 20):
                    flash("学分需在 0-20 之间", "warning")
                else:
                    execute("""
                    INSERT INTO course (name, teacher_id, capacity, credits, semester, status)
                    VALUES (%s, %s, %s, %s, %s, 'active')
                    """, (name, u[0], capacity, credits, semester))
                    flash("课程创建成功", "success")
                    return redirect(url_for("home"))
    return render_template("course_form.html", user=u, course=None)


@app.route("/courses/<int:course_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("teacher")
def course_edit(course_id):
    u = current_user()
    c = query("""
    SELECT course_id, name, capacity, credits, semester, status
    FROM course WHERE course_id=%s
    """, (course_id,), fetch="one")
    if c is None:
        abort(404)
    if not is_my_course(course_id, u[0]):
        abort(403)
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        capacity = request.form.get("capacity", "").strip()
        credits = request.form.get("credits", "").strip()
        semester = request.form.get("semester", "").strip() or c[4]
        status = request.form.get("status", "active")
        try:
            capacity = int(capacity)
            credits = float(credits)
        except ValueError:
            flash("容量与学分必须是数字", "warning")
        else:
            if not name:
                flash("课程名称不能为空", "warning")
            elif status not in ("active", "closed", "cancelled"):
                flash("课程状态不合法", "warning")
            elif not (0 < capacity <= 500):
                flash("容量需在 1-500 之间", "warning")
            elif not (0 < credits <= 20):
                flash("学分需在 0-20 之间", "warning")
            else:
                with get_conn() as conn:
                    cur = conn.cursor()
                    cur.execute("BEGIN")
                    try:
                        # 锁课程行, 与选课事务互斥: 防止"教师缩容量"和"学生选课"交错,
                        # 导致 capacity 被改到小于当前已选人数.
                        cur.execute(
                            f"SELECT course_id FROM course WHERE course_id={course_id} FOR UPDATE")
                        cur.fetchone()
                        cur.execute(
                            f"SELECT COUNT(*) FROM enrollment "
                            f"WHERE course_id={course_id} AND status='active'")
                        enrolled = cur.fetchone()[0]
                        if capacity < enrolled:
                            cur.execute("ROLLBACK")
                            flash(f"容量不能小于当前已选人数（{enrolled} 人）", "warning")
                        else:
                            cur.execute(_fmt("""
                            UPDATE course SET name=%s, capacity=%s, credits=%s, semester=%s, status=%s
                            WHERE course_id=%s
                            """, (name, capacity, credits, semester, status, course_id)))
                            cur.execute("COMMIT")
                            flash("课程信息已更新", "success")
                            return redirect(url_for("home"))
                    except Exception:
                        cur.execute("ROLLBACK")
                        raise
    return render_template("course_form.html", user=u, course=c)


# ---- 课程详情 ----
@app.route("/courses/<int:course_id>")
@login_required
def course_detail(course_id):
    u = current_user()
    course = query("""
    SELECT c.course_id, c.name, c.capacity, c.credits, c.status,
           t.real_name AS teacher_name, t.username AS teacher_username,
           c.course_id IN (SELECT course_id FROM enrollment WHERE student_id=%s AND status='active') AS enrolled
    FROM course c JOIN user t ON c.teacher_id = t.user_id
    WHERE c.course_id = %s
    """, (u[0], course_id), fetch="one")
    if course is None:
        abort(404)
    owner = (u[2] == "teacher" and is_my_course(course_id, u[0]))
    enrolled = is_enrolled(course_id, u[0]) if u[2] == "student" else False
    # 只有授课教师或已选课学生才能看到资料清单 (未选课仍可浏览课程信息以便选课)
    can_view_materials = owner or enrolled
    materials = []
    kw = request.args.get("q", "").strip()
    ftype = request.args.get("type", "").strip()
    if can_view_materials:
        sql = ("SELECT material_id, title, description, file_type, file_size, created_at "
               "FROM material WHERE course_id=%s AND status='active' AND visibility='course'")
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
    if u[2] == "student":
        notes = query("""
        SELECT note_id, title, content, created_at, updated_at
        FROM note WHERE student_id = %s AND course_id = %s
        ORDER BY updated_at DESC
        """, (u[0], course_id))
        if enrolled:
            my_materials = query("""
            SELECT material_id, title, description, file_type, file_size, created_at
            FROM material
            WHERE course_id = %s AND uploader_id = %s AND visibility = 'private'
              AND status = 'active'
            ORDER BY created_at DESC
            """, (course_id, u[0]))
    enroll_count = query("SELECT COUNT(*) FROM enrollment WHERE course_id=%s AND status='active'",
                         (course_id,), fetch="one")[0]
    # 授课教师可见选课学生名单 (学生之间互相不可见)
    roster = []
    if owner:
        roster = query("""
        SELECT u.user_id, u.username, u.real_name, e.enrolled_at
        FROM enrollment e JOIN user u ON e.student_id = u.user_id
        WHERE e.course_id = %s AND e.status = 'active'
        ORDER BY e.enrolled_at
        """, (course_id,))
    return render_template("course_detail.html", user=u, course=course,
                           materials=materials, notes=notes, enroll_count=enroll_count,
                           owner=owner, can_view_materials=can_view_materials,
                           enrolled=enrolled, kw=kw, ftype=ftype,
                           my_materials=my_materials, roster=roster)


@app.route("/api/courses/<int:course_id>/roster")
@login_required
def course_roster_api(course_id):
    """授课教师轮询选课名单, 用于详情页自动刷新 (仅本人课程)."""
    u = current_user()
    if u[2] != "teacher" or not is_my_course(course_id, u[0]):
        abort(403)
    rows = query("""
    SELECT u.user_id, u.username, u.real_name, e.enrolled_at
    FROM enrollment e JOIN user u ON e.student_id = u.user_id
    WHERE e.course_id = %s AND e.status = 'active'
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


# ============================================================
# P3: 教学资料 (教师) + 个人笔记 (学生)
# ============================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
ALLOWED_EXT = {"pdf", "doc", "docx", "txt", "md", "ppt", "pptx"}
MAX_FILE_SIZE = 20 * 1024 * 1024


def _ext_of(filename):
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


@app.route("/courses/<int:course_id>/materials/upload", methods=["POST"])
@login_required
def material_upload(course_id):
    """教师给自教课程上传公开资料; 已选课学生上传自己的私有学习资料."""
    u = current_user()
    if u[2] == "teacher":
        if not is_my_course(course_id, u[0]):
            abort(403)
        visibility = "course"
    else:
        if not is_enrolled(course_id, u[0]):
            abort(403)
        visibility = "private"

    f = request.files.get("file")
    title = request.form.get("title", "").strip()
    desc = request.form.get("description", "").strip()

    if f is None or not f.filename:
        flash("请选择要上传的文件", "warning")
        return redirect(url_for("course_detail", course_id=course_id))

    ext = _ext_of(f.filename)
    if ext not in ALLOWED_EXT:
        flash(f"不支持的文件类型 .{ext}，仅允许 {', '.join(sorted(ALLOWED_EXT))}", "danger")
        return redirect(url_for("course_detail", course_id=course_id))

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
        f.save(abs_path)
        mid = execute_and_lastid("""
            INSERT INTO material
                (course_id, uploader_id, title, description, file_path,
                 file_type, file_size, visibility, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'active')
        """, (course_id, u[0], title or f.filename, desc, rel_path, ext, size, visibility))
    except Exception as e:
        if os.path.exists(abs_path):
            os.remove(abs_path)          # 入库失败不留孤儿文件
        flash(f"上传失败: {e}", "danger")
        return redirect(url_for("course_detail", course_id=course_id))

    _try_index(rag_index.reindex_material, mid)   # P4: 上传成功即建索引
    flash("资料上传成功", "success")
    return redirect(url_for("course_detail", course_id=course_id))


@app.route("/materials/<int:material_id>/delete", methods=["POST"])
@login_required
def material_delete(material_id):
    """软删除: 只改 status, 文件保留 (P4 同步失效 chunk).
    教师可删自己课程的资料; 学生可删自己上传的私有资料."""
    u = current_user()
    m = query("SELECT material_id, course_id, uploader_id FROM material "
              "WHERE material_id=%s AND status='active'", (material_id,), fetch="one")
    if m is None:
        abort(404)
    if m[2] != u[0]:
        abort(403)
    if u[2] == "teacher" and not is_my_course(m[1], u[0]):
        abort(403)
    if u[2] == "student" and not is_enrolled(m[1], u[0]):
        abort(403)
    execute("UPDATE material SET status='deleted', deleted_at=CURRENT_TIMESTAMP "
            "WHERE material_id=%s", (material_id,))
    _try_index(rag_index.delete_chunks, "material", material_id)  # P4: 失效 chunk
    flash("资料已删除", "info")
    return redirect(url_for("course_detail", course_id=m[1]))


@app.route("/materials/<int:material_id>/edit", methods=["GET", "POST"])
@login_required
def material_edit(material_id):
    """修改资料标题/简介 (教师改自己课程的; 学生改自己上传的私有资料)."""
    u = current_user()
    m = query("SELECT material_id, course_id, uploader_id, title, description, visibility "
              "FROM material WHERE material_id=%s AND status='active'",
              (material_id,), fetch="one")
    if m is None:
        abort(404)
    if m[2] != u[0]:
        abort(403)
    if u[2] == "teacher" and not is_my_course(m[1], u[0]):
        abort(403)
    if u[2] == "student" and (m[5] != "private" or not is_enrolled(m[1], u[0])):
        abort(403)
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        if not title:
            flash("资料标题不能为空", "warning")
        else:
            execute("UPDATE material SET title=%s, description=%s WHERE material_id=%s",
                    (title, description, material_id))
            _try_index(rag_index.reindex_material, material_id)  # 标题参与索引, 需重建
            flash("资料信息已更新", "success")
            return redirect(url_for("course_detail", course_id=m[1]))
    return render_template("material_edit.html", user=u, material=m)


@app.route("/materials/<int:material_id>/download")
@login_required
def material_download(material_id):
    """下载权限: 学生必须已选该课 (私有资料仅上传者本人); 教师必须是该课授课教师."""
    u = current_user()
    m = query("SELECT material_id, course_id, file_path, status, uploader_id, visibility "
              "FROM material WHERE material_id=%s", (material_id,), fetch="one")
    if m is None or m[3] != "active":
        abort(404)
    if m[5] == "private" and m[4] != u[0]:
        abort(403)                       # 学生私有学习资料, 他人不可下载
    if u[2] == "student":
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
@role_required("student")
def note_create(course_id):
    u = current_user()
    if not is_enrolled(course_id, u[0]):
        abort(403)                        # 没选课不能写该课笔记
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    if not title or not content:
        flash("标题和内容都不能为空", "warning")
        return redirect(url_for("course_detail", course_id=course_id))
    nid = execute_and_lastid(
        "INSERT INTO note (student_id, course_id, title, content) "
        "VALUES (%s, %s, %s, %s)", (u[0], course_id, title, content))
    _try_index(rag_index.reindex_note, nid)   # P4: 新建笔记即建索引
    flash("笔记已保存", "success")
    return redirect(url_for("course_detail", course_id=course_id))


@app.route("/notes/<int:note_id>/edit", methods=["POST"])
@login_required
@role_required("student")
def note_edit(note_id):
    u = current_user()
    n = query("SELECT note_id, student_id, course_id FROM note WHERE note_id=%s",
              (note_id,), fetch="one")
    if n is None:
        abort(404)
    if n[1] != u[0]:
        abort(403)                        # 服务端校验归属, 不依赖前端隐藏按钮
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    if not title or not content:
        flash("标题和内容都不能为空", "warning")
    else:
        execute("UPDATE note SET title=%s, content=%s WHERE note_id=%s",
                (title, content, note_id))
        _try_index(rag_index.reindex_note, note_id)   # P4: 编辑即重建索引
        flash("笔记已更新", "success")
    return redirect(url_for("course_detail", course_id=n[2]))


@app.route("/notes/<int:note_id>/delete", methods=["POST"])
@login_required
@role_required("student")
def note_delete(note_id):
    u = current_user()
    n = query("SELECT note_id, student_id, course_id FROM note WHERE note_id=%s",
              (note_id,), fetch="one")
    if n is None:
        abort(404)
    if n[1] != u[0]:
        abort(403)
    execute("DELETE FROM note WHERE note_id=%s", (note_id,))
    _try_index(rag_index.delete_chunks, "note", note_id)   # P4: 删除即清 chunk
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


def _rag_scope_stats(u):
    """权限审计: 当前用户在 SQL 层可检索的范围, 以及被排除的数据量."""
    uid, role = u[0], u[2]
    if role == "student":
        enrolled = ("SELECT course_id FROM enrollment "
                    "WHERE student_id=%s AND status='active'")
        mats = query(
            "SELECT COUNT(*) FROM material WHERE status='active' "
            "AND visibility='course' AND course_id IN (" + enrolled + ")",
            (uid,), fetch="one")[0]
        notes = query("SELECT COUNT(*) FROM note WHERE student_id=%s",
                      (uid,), fetch="one")[0]
        chunks = query(
            "SELECT COUNT(*) FROM doc_chunk WHERE "
            "(course_id IN (" + enrolled + ") AND visibility='course') "
            "OR (owner_id=%s AND visibility='private')",
            (uid, uid), fetch="one")[0]
        ex_notes = query(
            "SELECT COUNT(*) FROM note WHERE student_id<>%s "
            "AND course_id IN (" + enrolled + ")",
            (uid, uid), fetch="one")[0]
        ex_chunks = query(
            "SELECT COUNT(*) FROM doc_chunk WHERE source_type='note' "
            "AND owner_id<>%s AND course_id IN (" + enrolled + ")",
            (uid, uid), fetch="one")[0]
        desc = "已选课程的教师公开资料 ∪ 我的个人笔记"
    else:
        mine = "SELECT course_id FROM course WHERE teacher_id=%s"
        mats = query(
            "SELECT COUNT(*) FROM material WHERE status='active' "
            "AND visibility='course' AND course_id IN (" + mine + ")",
            (uid,), fetch="one")[0]
        notes = query(
            "SELECT COUNT(*) FROM note WHERE course_id IN (" + mine + ")",
            (uid,), fetch="one")[0]
        chunks = query(
            "SELECT COUNT(*) FROM doc_chunk WHERE visibility='course' "
            "AND course_id IN (" + mine + ")",
            (uid,), fetch="one")[0]
        ex_notes = notes
        ex_chunks = query(
            "SELECT COUNT(*) FROM doc_chunk WHERE source_type='note' "
            "AND course_id IN (" + mine + ")",
            (uid,), fetch="one")[0]
        desc = "我负责课程的教师公开资料（学生私有笔记不可检索）"
    return {"materials": mats, "notes": notes, "chunks": chunks,
            "ex_notes": ex_notes, "ex_chunks": ex_chunks, "desc": desc}


@app.route("/ask", methods=["GET", "POST"])
@login_required
def ask():
    """RAG 问答: 检索(权限下推) → LLM → 落 qa_log + qa_citation → 展示引用."""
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
            # 1) 检索: 权限过滤与排序在同一条 SQL 内完成, 并记录检索解释
            hits, retrieval = rag_index.retrieve_with_meta(
                u, question, top_k=ASK_TOP_K, mode=mode)

            # 2) 组装上下文 (附来源标题 / 课程名)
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
                    "kind": "课程资料" if st == "material" else "我的笔记",
                    "title": title,
                    "content": content,
                    "visibility": vis,
                    "score": h[8] if len(h) > 8 else None,
                    "distance": h[9] if len(h) > 9 else None,
                })

            # 3) 调 LLM (无 Key 自动降级为检索摘要)
            answer_text, used_llm = llm.answer(question, contexts)

            # 4) 落库: 问答日志 + 引用溯源 (同一事务, 避免"有答案无引用"的半成品)
            with get_conn() as conn:
                cur = conn.cursor()
                cur.execute("BEGIN")
                try:
                    cur.execute(_fmt(
                        "INSERT INTO qa_log (asker_id, question, answer) VALUES (%s, %s, %s)",
                        (u[0], question, answer_text)))
                    cur.execute("SELECT LAST_INSERT_ID()")
                    qa_id = cur.fetchone()[0]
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

    history = query("""
        SELECT q.qa_id, q.question, q.created_at,
               (SELECT COUNT(*) FROM qa_citation c WHERE c.qa_id = q.qa_id) AS n_cite
        FROM qa_log q
        WHERE q.asker_id = %s
        ORDER BY q.qa_id DESC LIMIT 10
    """, (u[0],))
    return render_template("ask.html", user=u, question=question,
                           result=result, history=history, scope=scope,
                           mode=mode, mode_labels=MODE_LABELS,
                           llm_ready=llm.is_available())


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
    if st == "material":
        src = query("SELECT material_id, file_path FROM material WHERE material_id=%s",
                    (sid,), fetch="one")
    else:
        src = query("SELECT note_id, course_id FROM note WHERE note_id=%s",
                    (sid,), fetch="one")
    return render_template("evidence.html", user=u, ctx=ctx, title=title,
                           course=cname[0] if cname else "",
                           chunk_index=ci, source_type=st,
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
    SELECT user_id, username, real_name, role, email, created_at
    FROM user WHERE user_id=%s
    """, (u[0],), fetch="one")
    if me[3] == "teacher":
        stats = {
            "课程数": query("SELECT COUNT(*) FROM course WHERE teacher_id=%s", (u[0],), fetch="one")[0],
            "资料数": query("""
                SELECT COUNT(*) FROM material m JOIN course c ON m.course_id=c.course_id
                WHERE c.teacher_id=%s AND m.status='active'
            """, (u[0],), fetch="one")[0],
        }
    else:
        stats = {
            "已选课程": query("SELECT COUNT(*) FROM enrollment WHERE student_id=%s AND status='active'",
                         (u[0],), fetch="one")[0],
            "我的笔记": query("SELECT COUNT(*) FROM note WHERE student_id=%s", (u[0],), fetch="one")[0],
            "提问次数": query("SELECT COUNT(*) FROM qa_log WHERE asker_id=%s", (u[0],), fetch="one")[0],
        }
    return render_template("profile.html", user=u, me=me, stats=stats)


@app.route("/profile/password", methods=["POST"])
@login_required
def profile_password():
    u = current_user()
    old = request.form.get("old_password", "")
    new = request.form.get("new_password", "")
    me = query("SELECT password_hash FROM user WHERE user_id=%s", (u[0],), fetch="one")
    if not check_password_hash(me[0], old):
        flash("原密码错误", "danger")
    elif len(new) < 6:
        flash("新密码至少 6 位", "warning")
    else:
        execute("UPDATE user SET password_hash=%s WHERE user_id=%s",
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
