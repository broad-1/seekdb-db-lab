"""录屏/验收用: 只读查询演示库, 打印 SQL 与结果, 作为"数据库真实变化"的证据.

嵌入式 SeekDB 是单写者: 运行本脚本前必须先正常停掉 app.py
    pkill -TERM -f '[p]ython app.py'      # 不要用 kill -9
脚本只执行 SELECT / SHOW / EXPLAIN, 不修改任何数据, 结束时正常 close 落盘.

用法 (WSL):
    source ~/seekdb-labs/project2/.venv/bin/activate
    cd /mnt/d/课件报告/大三上/数据库/实验/大实验/project2
    python demo_sql.py flow      # 业务流证据: 课程人数 / 名单 / 学生选课 / 资料与分块
    python demo_sql.py sql       # 普通条件查询 + 多表 JOIN + 聚合统计
    python demo_sql.py index     # 索引定义 + EXPLAIN
    python demo_sql.py rag       # 向量分块的权限字段分布
    python demo_sql.py check     # 一致性校验 (应全部 0 行)
    python demo_sql.py all       # 以上全部
可用环境变量覆盖演示对象: DEMO_STUDENT / DEMO_TEACHER / DEMO_COURSE
(默认: 学生 202700130103 李大伟, 教师 T1002 陈娟, 课程 3 计算机网络)
"""
import os
import sys
import unicodedata

import db

STUDENT = os.getenv("DEMO_STUDENT", "202700130103")   # 李大伟
TEACHER = os.getenv("DEMO_TEACHER", "T1002")          # 陈娟
COURSE = int(os.getenv("DEMO_COURSE", "3"))           # 计算机网络 (陈娟)


def _w(s):
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in s)


def _cell(v, limit=36):
    s = "NULL" if v is None else str(v).replace("\n", " ")
    out, width = "", 0
    for ch in s:
        cw = _w(ch)
        if width + cw > limit:
            return out + "…"
        out += ch
        width += cw
    return out


def show(title, sql, cols=None, raw=False):
    """cols: 表头 (SeekDB 嵌入式游标没有 description, 只能显式给出); None 则不打表头.
    raw=True: 逐行原样输出 (EXPLAIN 计划等长文本, 不截断)."""
    print(f"\n### {title}")
    print("\n".join("    " + ln for ln in sql.strip().splitlines()))
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(sql)
        rows = cur.fetchall()
    if raw:
        for r in rows:
            print("  " + " ".join("" if v is None else str(v) for v in r))
        print(f"  ({len(rows)} 行)")
        return
    body = [[_cell(v) for v in r] for r in rows]
    table = ([[_cell(c) for c in cols]] if cols else []) + body
    ncol = max((len(r) for r in table), default=0)
    widths = [max(_w(r[i]) for r in table if i < len(r)) for i in range(ncol)]
    for n, row in enumerate(table):
        print("  " + " | ".join(v + " " * (widths[i] - _w(v)) for i, v in enumerate(row)))
        if cols and n == 0:
            print("  " + "-+-".join("-" * w for w in widths))
    print(f"  ({len(rows)} 行)")


def flow():
    show(f"课程 {COURSE} 的容量与当前有效选课人数 (LEFT JOIN + GROUP BY)", f"""
SELECT c.course_id, c.name, c.capacity,
       COUNT(e.enrollment_id) AS enrolled,
       c.capacity - COUNT(e.enrollment_id) AS remaining
FROM course c
LEFT JOIN enrollment e ON e.course_id = c.course_id AND e.status = 'active'
WHERE c.course_id = {COURSE}
GROUP BY c.course_id, c.name, c.capacity""", ["course_id","name","capacity","enrolled","remaining"])
    show(f"课程 {COURSE} 的选课记录 (含已退课, 看 status / dropped_at)", f"""
SELECT e.enrollment_id, e.student_id, u.real_name, e.status,
       e.enrolled_at, e.dropped_at
FROM enrollment e JOIN account u ON u.username = e.student_id
WHERE e.course_id = {COURSE}
ORDER BY e.enrollment_id""", ["enrollment_id","student_id","real_name","status","enrolled_at","dropped_at"])
    show(f"学生 {STUDENT} 的在修课程与分学期学分", f"""
SELECT c.semester, COUNT(*) AS courses, SUM(c.credits) AS credits
FROM enrollment e JOIN course c ON c.course_id = e.course_id
WHERE e.student_id = '{STUDENT}' AND e.status = 'active' AND c.status = 'active'
GROUP BY c.semester ORDER BY c.semester""", ["semester","courses","credits"])
    show(f"学生 {STUDENT} 的累计学分缓存 (student 表冗余列)", f"""
SELECT s.username, a.real_name, s.major, s.total_credits
FROM student s JOIN account a ON a.username = s.username
WHERE s.username = '{STUDENT}'""", ["username","real_name","major","total_credits"])
    show(f"课程 {COURSE} 的教师资料 (含软删除) 及其向量分块数", f"""
SELECT m.material_id, m.title, m.uploader_id, m.status,
       COUNT(d.chunk_id) AS chunks
FROM teacher_material m
LEFT JOIN doc_chunk d ON d.source_type = 'teacher_material' AND d.source_id = m.material_id
WHERE m.course_id = {COURSE}
GROUP BY m.material_id, m.title, m.uploader_id, m.status
ORDER BY m.material_id""", ["material_id","title","uploader_id","status","chunks"])
    show(f"学生 {STUDENT} 的笔记及其向量分块数", f"""
SELECT n.note_id, n.course_id, n.title, COUNT(d.chunk_id) AS chunks
FROM student_note n
LEFT JOIN doc_chunk d ON d.source_type = 'student_note' AND d.source_id = n.note_id
WHERE n.student_id = '{STUDENT}'
GROUP BY n.note_id, n.course_id, n.title
ORDER BY n.note_id""", ["note_id","course_id","title","chunks"])
    show("最近 5 条问答及引用数 (qa_log + qa_citation)", """
SELECT q.qa_id, q.asker_id, q.question, COUNT(c.qa_id) AS citations
FROM qa_log q LEFT JOIN qa_citation c ON c.qa_id = q.qa_id
GROUP BY q.qa_id, q.asker_id, q.question
ORDER BY q.qa_id DESC LIMIT 5""", ["qa_id","asker_id","question","citations"])

def sql():
    show("① 普通条件查询: 课程名或教师名模糊检索", """
SELECT c.course_id, c.name, c.credits, c.semester, a.real_name AS teacher
FROM course c JOIN account a ON c.teacher_id = a.username
WHERE c.status = 'active'
  AND (c.name LIKE '%网络%' OR a.real_name LIKE '%陈%')""", ["course_id","name","credits","semester","teacher"])
    show(f"② 多表 JOIN: 学生 {STUDENT} 的已选课程与授课教师 (enrollment-course-account)", f"""
SELECT c.course_id, c.name, c.credits, a.real_name AS teacher, e.enrolled_at
FROM enrollment e
JOIN course c  ON e.course_id = c.course_id
JOIN account a ON c.teacher_id = a.username
WHERE e.student_id = '{STUDENT}' AND e.status = 'active'
ORDER BY c.course_id""", ["course_id","name","credits","teacher","enrolled_at"])
    show("③ 聚合统计: 视图 v_course_stats, 按剩余名额升序 (满员课排最前)", """
SELECT course_id, name, teacher_id, capacity, enrolled, remaining
FROM v_course_stats ORDER BY remaining ASC, course_id LIMIT 6""", ["course_id","name","teacher_id","capacity","enrolled","remaining"])
    show("④ 聚合统计: 每位教师的课程数与有效资料数", """
SELECT a.username, a.real_name AS teacher,
       COUNT(DISTINCT c.course_id) AS courses,
       COUNT(DISTINCT m.material_id) AS materials
FROM account a
LEFT JOIN course c           ON c.teacher_id = a.username
LEFT JOIN teacher_material m ON m.course_id = c.course_id AND m.status = 'active'
WHERE a.role = 'teacher'
GROUP BY a.username, a.real_name ORDER BY a.username""", ["username","teacher","courses","materials"])
    show("⑤ 学分缓存对账: cached_total 与实时聚合不一致的学生 (应 0 行)", """
SELECT username, cached_total, recomputed_total
FROM v_student_credits WHERE cached_total <> recomputed_total""",
         ["username","cached_total","recomputed_total"])

def index():
    show("enrollment 表上的索引 (UNIQUE 防重复选课 + 两个单列索引)", """
SELECT index_name, non_unique, seq_in_index, column_name
FROM information_schema.statistics
WHERE table_schema = 'project2' AND table_name = 'enrollment'
ORDER BY index_name, seq_in_index""", ["index_name", "non_unique", "seq", "column"])
    show(f"EXPLAIN: 按学号查已选课程", f"""
EXPLAIN SELECT course_id FROM enrollment
WHERE student_id = '{STUDENT}' AND status = 'active'""", raw=True)


def rag():
    show("doc_chunk 按来源与可见性分布 (权限过滤依赖这几列)", """
SELECT source_type, visibility, COUNT(*) AS chunks,
       COUNT(DISTINCT owner_id) AS owners, COUNT(DISTINCT course_id) AS courses
FROM doc_chunk GROUP BY source_type, visibility ORDER BY source_type, visibility""", ["source_type","visibility","chunks","owners","courses"])
    show(f"学生 {STUDENT} 在 SQL 层可检索的分块数 vs 全库分块数", f"""
SELECT
  (SELECT COUNT(*) FROM doc_chunk
    WHERE (course_id IN (SELECT course_id FROM enrollment
                         WHERE student_id = '{STUDENT}' AND status = 'active')
           AND visibility = 'course')
       OR (owner_id = '{STUDENT}' AND visibility = 'private')) AS visible_chunks,
  (SELECT COUNT(*) FROM doc_chunk) AS all_chunks""", ["visible_chunks","all_chunks"])

def check():
    show("校验 1: 已选人数超过容量的课程 (应 0 行)", """
SELECT c.course_id, c.name, c.capacity, COUNT(e.enrollment_id) AS enrolled
FROM course c JOIN enrollment e ON c.course_id = e.course_id AND e.status = 'active'
GROUP BY c.course_id, c.name, c.capacity
HAVING COUNT(e.enrollment_id) > c.capacity""", ["course_id","name","capacity","enrolled"])
    show("校验 2: 来源已删除但仍残留的向量分块 (应 0 行)", """
SELECT chunk_id, source_type, source_id, chunk_index
FROM doc_chunk
WHERE (source_type = 'teacher_material' AND source_id NOT IN
        (SELECT material_id FROM teacher_material WHERE status = 'active'))
   OR (source_type = 'student_material' AND source_id NOT IN
        (SELECT material_id FROM student_material WHERE status = 'active'))
   OR (source_type = 'student_note' AND source_id NOT IN (SELECT note_id FROM student_note))
   OR (source_type = 'teacher_note' AND source_id NOT IN (SELECT note_id FROM teacher_note))""", ["chunk_id","source_type","source_id","chunk_index"])
    show("校验 4: 累计学分缓存与实时聚合不一致的学生 (应 0 行)", """
SELECT username, cached_total, recomputed_total
FROM v_student_credits WHERE cached_total <> recomputed_total""",
         ["username","cached_total","recomputed_total"])
    show("校验 3: 同一学期学分超过 20 的学生 (应 0 行)", """
SELECT e.student_id, c.semester, SUM(c.credits) AS credits
FROM enrollment e JOIN course c ON c.course_id = e.course_id
WHERE e.status = 'active' AND c.status = 'active'
GROUP BY e.student_id, c.semester
HAVING SUM(c.credits) > 20""", ["student_id","semester","credits"])

SECTIONS = {"flow": flow, "sql": sql, "index": index, "rag": rag, "check": check}


def main():
    names = sys.argv[1:] or ["all"]
    if "all" in names:
        names = list(SECTIONS)
    bad = [n for n in names if n not in SECTIONS]
    if bad:
        print(f"未知分组: {bad}; 可选: {', '.join(SECTIONS)} / all")
        return 2
    try:
        for n in names:
            print(f"\n================ {n} ================")
            SECTIONS[n]()
    except Exception as e:
        msg = str(e)
        if "socket" in msg or "lock" in msg.lower():
            print("\n[demo_sql] 数据库被占用: 请先 pkill -TERM -f '[p]ython app.py' 再运行。")
        raise
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
