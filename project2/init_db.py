"""P1 初始化: 建库 + schema.sql + seed.sql + 验证查询"""
import os, shutil, sys

import db

DATA_DIR = db.DB_DIR
os.makedirs(os.path.dirname(DATA_DIR), exist_ok=True)

if os.path.exists(DATA_DIR):
    shutil.rmtree(DATA_DIR)

import seekdb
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
    "users":      "SELECT COUNT(*) FROM user",
    "courses":    "SELECT COUNT(*) FROM course",
    "enrollments":"SELECT COUNT(*) FROM enrollment",
    "materials":  "SELECT COUNT(*) FROM material",
    "notes":      "SELECT COUNT(*) FROM note",
}
for name, q in checks.items():
    cursor.execute(q)
    print(f"  {name:12s}: {cursor.fetchone()[0]}")

# ---- P1 要求的 5 条业务查询 ----
print("\n=== P1 业务查询 (报告要写) ===")

# Q1: 单表 - 列出所有活跃课程
cursor.execute("SELECT course_id, name, capacity FROM course WHERE status='active' ORDER BY course_id")
print("Q1 活跃课程:", cursor.fetchall())

# Q2: 多表 JOIN - 学号 2023010101 选了哪些课
cursor.execute("""
SELECT c.name, c.credits, t.real_name AS teacher
FROM enrollment e
JOIN course c ON e.course_id = c.course_id
JOIN user t   ON c.teacher_id = t.user_id
JOIN user s   ON e.student_id = s.user_id
WHERE s.username = '2023010101' AND e.status = 'active'
ORDER BY c.course_id
""")
print("Q2 2023010101 选课详情:", cursor.fetchall())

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
FROM material m
JOIN course c ON m.course_id = c.course_id
JOIN user u   ON m.uploader_id = u.user_id
WHERE u.username = 'T1001' AND m.status = 'active'
ORDER BY c.name, m.title
""")
print("Q4 刘博上传的资料:", cursor.fetchall())

# Q5: 事务完整性测试 - 选课并验证容量
cursor.execute("SELECT COUNT(*) FROM enrollment WHERE course_id=2 AND status='active'")
before = cursor.fetchone()[0]
cursor.execute("BEGIN")
cursor.execute("INSERT INTO enrollment (student_id, course_id) VALUES (6, 2)")  # emily 选 OS
cursor.execute("COMMIT")
cursor.execute("SELECT COUNT(*) FROM enrollment WHERE course_id=2 AND status='active'")
after = cursor.fetchone()[0]
print(f"Q5 事务验证: OS 选课数 {before} -> {after}")

# Q6: UNIQUE 约束验证
try:
    cursor.execute("INSERT INTO enrollment (student_id, course_id) VALUES (4, 1)")  # charlie 重复选 DB
    print("Q6 FAIL: UNIQUE 约束未触发!")
except Exception as e:
    print(f"Q6 UNIQUE 约束拦截: {str(e)[:60]}")

# Q7: 视图 - 课程容量统计
cursor.execute("SELECT course_id, name, capacity, enrolled, remaining "
               "FROM v_course_stats ORDER BY course_id")
print("Q7 课程统计视图:", cursor.fetchall())

# Q8: 视图 - 资料按课程/类型统计
cursor.execute("SELECT course_name, file_type, cnt FROM v_material_stats "
               "ORDER BY course_id, file_type")
print("Q8 资料统计视图:", cursor.fetchall())

conn.close()
inst.close()
print("\n=== P1 全部完成 ✓ ===")
