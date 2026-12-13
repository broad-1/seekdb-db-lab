"""P1 初始化: 建库 + schema.sql + seed.sql + 验证查询"""
import os, shutil, sys

import db

DATA_DIR = db.DB_DIR
os.makedirs(os.path.dirname(DATA_DIR), exist_ok=True)

if os.path.exists(DATA_DIR):
    shutil.rmtree(DATA_DIR)

seekdb = db.seekdb
print(f"seekdb version: {seekdb.__version__}")
print(f"数据目录: {DATA_DIR}")

# 建库
inst = seekdb.open(db_dir=DATA_DIR)
conn = seekdb.connect(database="test", autocommit=True)
cursor = conn.cursor()
cursor.execute("CREATE DATABASE IF NOT EXISTS project2")
conn.close()

# 连到 project2
conn = seekdb.connect(database="project2", autocommit=True)
cursor = conn.cursor()
print("Connected to project2")

def strip_comments(sql: str) -> str:
    """去掉 -- 行注释 和 /* */ 块注释."""
    import re
    sql = re.sub(r'/\*.*?\*/', '', sql, flags=re.DOTALL)
    out_lines = []
    for line in sql.splitlines():
        # 去掉字符串外的 -- 注释 (简化处理: 整行 -- 开头的直接跳过)
        stripped = line.lstrip()
        if stripped.startswith('--'):
            continue
        # 行内 -- : 粗略处理 (-- 不在单引号内时截断)
        in_str = False
        quote = None
        cut = -1
        for i, ch in enumerate(line):
            if in_str:
                if ch == quote:
                    in_str = False
            else:
                if ch in ("'", '"', "`"):
                    in_str, quote = True, ch
                elif line[i:i+2] == '--':
                    cut = i
                    break
        if cut >= 0:
            line = line[:cut]
        out_lines.append(line)
    return "\n".join(out_lines)


def split_sql(sql: str) -> list[str]:
    """按 SQL 语句边界分号切分, 忽略字符串内的分号."""
    stmts, buf, in_str, quote = [], [], False, None
    for ch in sql:
        if in_str:
            buf.append(ch)
            if ch == quote:
                in_str = False
        else:
            if ch in ("'", '"', "`"):
                in_str, quote = True, ch
                buf.append(ch)
            elif ch == ";":
                s = "".join(buf).strip()
                if s:
                    stmts.append(s)
                buf.clear()
            else:
                buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts

# 执行 schema.sql
schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
with open(schema_path, "r", encoding="utf-8") as f:
    sql = f.read()
sql = strip_comments(sql)
stmts = split_sql(sql)
stmts = [s for s in stmts if not s.upper().startswith("CREATE DATABASE") and not s.upper().startswith("USE ")]
for stmt in stmts:
    try:
        cursor.execute(stmt)
    except Exception as e:
        if "doesn't exist" in str(e).lower() or "unknown table" in str(e).lower():
            pass
        else:
            print(f"  SQL ERR: {e}\n    --> {stmt[:100]}")
            raise SystemExit(1)
print(f"schema.sql: 全部成功 ({len(stmts)} 条语句)")

# 执行 seed.sql
seed_path = os.path.join(os.path.dirname(__file__), "seed.sql")
with open(seed_path, "r", encoding="utf-8") as f:
    sql = f.read()
sql = strip_comments(sql)
stmts = split_sql(sql)
for stmt in stmts:
    try:
        cursor.execute(stmt)
    except Exception as e:
        if "doesn't exist" in str(e).lower():
            pass
        else:
            print(f"  seed SQL ERR: {e}\n    --> {stmt[:100]}")
            raise SystemExit(1)
print(f"seed.sql: 全部成功 ({len(stmts)} 条语句)")

# ---- 验证 ----
print("\n=== 数据验证 ===")
checks = {
    "accounts":       "SELECT COUNT(*) FROM account",
    "students":       "SELECT COUNT(*) FROM student",
    "teachers":       "SELECT COUNT(*) FROM teacher",
    "courses":        "SELECT COUNT(*) FROM course",
    "enrollments":    "SELECT COUNT(*) FROM enrollment",
    "t_materials":    "SELECT COUNT(*) FROM teacher_material",
    "s_materials":    "SELECT COUNT(*) FROM student_material",
    "s_notes":        "SELECT COUNT(*) FROM student_note",
    "t_notes":        "SELECT COUNT(*) FROM teacher_note",
}
for name, q in checks.items():
    cursor.execute(q)
    print(f"  {name:12s}: {cursor.fetchone()[0]}")

# ---- P1 要求的 5 条业务查询 ----
print("\n=== P1 业务查询 (报告要写) ===")

# Q1: 单表 - 列出所有活跃课程
cursor.execute("SELECT course_id, name, capacity FROM course WHERE status='active' ORDER BY course_id")
print("Q1 活跃课程:", cursor.fetchall())

# Q2: 多表 JOIN - 学号 202700130101 选了哪些课
cursor.execute("""
SELECT c.name, c.credits, t.real_name AS teacher
FROM enrollment e
JOIN course c  ON e.course_id = c.course_id
JOIN account t ON c.teacher_id = t.username
JOIN account s ON e.student_id = s.username
WHERE s.username = '202700130101' AND e.status = 'active'
ORDER BY c.course_id
""")
print("Q2 202700130101 选课详情:", cursor.fetchall())

# Q3: 聚合统计 - 每门课已选/剩余容量
cursor.execute("""
SELECT c.name, c.capacity,
       COUNT(e.enrollment_id) AS enrolled,
       c.capacity - COUNT(e.enrollment_id) AS remaining
FROM course c LEFT JOIN enrollment e ON c.course_id = e.course_id AND e.status = 'active'
GROUP BY c.course_id, c.name, c.capacity
ORDER BY remaining ASC
""")
print("Q3 课程容量统计:", cursor.fetchall())

# Q4: 带条件筛选 - 刘博老师上传的资料
cursor.execute("""
SELECT m.title, m.file_type, m.file_size,
       c.name AS course_name
FROM teacher_material m
JOIN course c  ON m.course_id = c.course_id
JOIN account u ON m.uploader_id = u.username
WHERE u.username = 'T1001' AND m.status = 'active'
ORDER BY c.name, m.title
""")
print("Q4 刘博上传的资料:", cursor.fetchall())

# ---- 学分缓存预热: 用 enrollment + course 实时聚合值回填 student.total_credits ----
print("\n=== 学分缓存预热 ===")
cursor.execute("SELECT username FROM student ORDER BY username")
for (sid,) in cursor.fetchall():
    cursor.execute(f"""
        SELECT COALESCE(SUM(c.credits), 0)
        FROM enrollment e JOIN course c ON e.course_id = c.course_id
        WHERE e.student_id = '{sid}' AND e.status = 'active' AND c.status = 'active'
    """)
    total = cursor.fetchone()[0]
    cursor.execute(f"UPDATE student SET total_credits = {float(total)} WHERE username = '{sid}'")
print("  student.total_credits 已按实际选课回填")

# Q5: 事务完整性测试 - 选课 + 学分缓存必须在同一事务内一起更新
cursor.execute("SELECT COUNT(*) FROM enrollment WHERE course_id=2 AND status='active'")
before = cursor.fetchone()[0]
cursor.execute("SELECT total_credits FROM student WHERE username='202700130104'")
before_credit = cursor.fetchone()[0]
cursor.execute("BEGIN")
cursor.execute("INSERT INTO enrollment (student_id, course_id) VALUES ('202700130104', 2)")  # emily 选 OS
# 缓存维护与业务写入同事务: 任一失败都会一起回滚, 不会出现"选了课但学分没加"
cursor.execute("UPDATE student SET total_credits = total_credits + 4.0 "
               "WHERE username='202700130104'")
# 选课履历与业务写入同事务: 保证"有选课记录就一定有对应的履历事件"
cursor.execute("INSERT INTO enroll_log (student_id, course_id, action, course_name, "
               "credits, semester) VALUES ('202700130104', 2, 'enroll', '操作系统', 4.0, '2025-2026-1')")
cursor.execute("COMMIT")
cursor.execute("SELECT COUNT(*) FROM enrollment WHERE course_id=2 AND status='active'")
after = cursor.fetchone()[0]
cursor.execute("SELECT total_credits FROM student WHERE username='202700130104'")
after_credit = cursor.fetchone()[0]
print(f"Q5 事务验证: OS 选课数 {before} -> {after}; "
      f"学分缓存 {before_credit} -> {after_credit}")

# Q6: UNIQUE 约束验证
try:
    cursor.execute("INSERT INTO enrollment (student_id, course_id) VALUES ('202700130102', 1)")  # charlie 重复选 DB
    print("Q6 FAIL: UNIQUE 约束未触发!")
except Exception as e:
    print(f"Q6 UNIQUE 约束拦截: {str(e)[:60]}")

# ---- 选课履历回填: 已有选课都必须能在履历里看到一条 enroll 事件 ----
# enrollment 表保存"当前状态", enroll_log 保存"发生过的每件事"。
# 种子数据只给了几条演示履历, 其余选课在这里补齐, 否则学生的"选课履历"页会漏掉正在修的课。
print("\n=== 选课履历回填 ===")
cursor.execute("""
    SELECT e.student_id, e.course_id, e.enrolled_at, c.name, c.credits, c.semester
    FROM enrollment e JOIN course c ON e.course_id = c.course_id
""")
enroll_rows = cursor.fetchall()
cursor.execute("SELECT student_id, course_id FROM enroll_log WHERE action='enroll'")
already = {(str(s), int(c)) for s, c in cursor.fetchall()}
backfilled = 0
for sid, cid, at, cname, credits, sem in enroll_rows:
    if (str(sid), int(cid)) in already:
        continue                      # 已有该课的选课事件（含退课后重选），不重复写
    cursor.execute(
        "INSERT INTO enroll_log (student_id, course_id, action, action_at, "
        "course_name, credits, semester) "
        f"VALUES ('{sid}', {int(cid)}, 'enroll', '{at}', '{cname}', {float(credits)}, '{sem}')")
    backfilled += 1
cursor.execute("SELECT COUNT(*) FROM enroll_log")
print(f"  回填 {backfilled} 条选课事件, enroll_log 共 {cursor.fetchone()[0]} 条")

# Q7: 视图 - 课程容量统计
cursor.execute("SELECT course_id, name, capacity, enrolled, remaining "
               "FROM v_course_stats ORDER BY course_id")
print("Q7 课程统计视图:", cursor.fetchall())

# Q8: 视图 - 资料按课程/类型统计
cursor.execute("SELECT course_name, file_type, cnt FROM v_material_stats "
               "ORDER BY course_id, file_type")
print("Q8 资料统计视图:", cursor.fetchall())

# Q9: 视图 - 学分缓存对账 (cached_total 必须等于 recomputed_total)
cursor.execute("SELECT COUNT(*) FROM v_student_credits "
               "WHERE cached_total <> recomputed_total")
mismatch = cursor.fetchone()[0]
print(f"Q9 学分缓存对账: 不一致记录数 = {mismatch} (应为 0)")
cursor.execute("SELECT username, cached_total, recomputed_total FROM v_student_credits "
               "ORDER BY username LIMIT 5")
print("Q9 对账样本:", cursor.fetchall())

conn.close()
inst.close()
print("\n=== P1 全部完成 ✓ ===")
