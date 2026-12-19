"""教师端学情分析 —— 把 qa_log / qa_citation 从"只写不读"的日志变成业务数据.

全部指标用 SQL 实时聚合, 不额外维护统计表:
  - 高频问题: 问答日志按问题聚合
  - 资料引用排行 / 零引用资料: qa_citation 左连接 material
  - 课程覆盖率: 被引用过的资料数 / 资料总数
  - 知识盲区: 提问多但资料覆盖低的课程
  - 口径: 只统计教师可见来源 (课程公共资料 / 本人备课笔记) 的引用;
    只要一次提问引用过学生私有资料或私有笔记, 整条提问都不进看板,
    哪怕它同时引用了教师公共资料

依赖 db.py 的共享连接, 不 import app, 避免循环依赖.
"""
from collections import Counter

import db


def _qall(sql):
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(sql)
        return cur.fetchall()


def _lit(v):
    """把工号/学号 (字符串主键, 如 'T1002') 转成 SQL 字符串字面量, 转义反斜杠与单引号."""
    return "'" + str(v).replace("\\", "\\\\").replace("'", "''") + "'"


def _qone(sql):
    rows = _qall(sql)
    return rows[0] if rows else None


# 教师看板只统计"教师自己有权看到"的来源: (表名, 主键列)。表名即 qa_citation.source_type 的取值。
#   teacher_material → 自己课程的公共资料, 学生提问引用它属于正常学情;
#   teacher_note     → 教师本人的备课笔记, 只有教师自己能检索到。
# 故意不包含 student_material / student_note: 它们是学生私有内容, 引用它们的提问
# (问题原文、提问人数) 属于学生隐私, 不能因为课程归这位教师就出现在教师看板上 ——
# 检索层已经禁止教师召回这些内容, 看板口径必须与之一致。
# 排除粒度是"整条提问"而不是"单条引用": 一次提问通常命中多个片段, 只要其中有一条来自
# 学生私有内容, 这条提问就整条不进看板, 否则问题原文仍会通过公共资料那条引用漏出去。
_TEACHER_SOURCES = (
    ("teacher_material", "material_id"),
    ("teacher_note", "note_id"),
)


def _pairs_for_teacher(tid):
    """返回 (qa_id, question, asker_id) 集合, 只覆盖教师可见来源的引用.

    引用过学生私有资料/笔记的提问整条排除, 不按单条引用过滤。
    """
    pairs = set()
    for table, key in _TEACHER_SOURCES:
        sql = f"""SELECT q.qa_id, q.question, q.asker_id
                  FROM qa_citation c
                  JOIN qa_log q ON q.qa_id = c.qa_id
                  JOIN {table} s ON c.source_type='{table}' AND c.source_id = s.{key}
                  JOIN course co ON co.course_id = s.course_id
                  WHERE co.teacher_id = {_lit(tid)}
                    AND NOT EXISTS (SELECT 1 FROM qa_citation c2
                                    WHERE c2.qa_id = q.qa_id
                                      AND c2.source_type IN
                                          ('student_note', 'student_material'))"""
        for r in _qall(sql):
            pairs.add((int(r[0]), r[1], str(r[2])))
    return pairs


def _qa_course_map(tid):
    """course_id -> {'qa': set(qa_id), 'askers': set(username)}, 同样只算教师可见来源.

    与 _pairs_for_teacher 保持同一口径: 引用过学生私有内容的提问整条排除。
    """
    out = {}
    for table, key in _TEACHER_SOURCES:
        sql = f"""SELECT s.course_id, q.qa_id, q.asker_id
                  FROM qa_citation c
                  JOIN qa_log q ON q.qa_id = c.qa_id
                  JOIN {table} s ON c.source_type='{table}' AND c.source_id = s.{key}
                  JOIN course co ON co.course_id = s.course_id
                  WHERE co.teacher_id = {_lit(tid)}
                    AND NOT EXISTS (SELECT 1 FROM qa_citation c2
                                    WHERE c2.qa_id = q.qa_id
                                      AND c2.source_type IN
                                          ('student_note', 'student_material'))"""
        for cid, qa_id, asker in _qall(sql):
            d = out.setdefault(int(cid), {"qa": set(), "askers": set()})
            d["qa"].add(int(qa_id))
            d["askers"].add(str(asker))
    return out


def teacher_dashboard(tid):
    """教师学情看板：课程统计由 SQL 聚合，问答与引用再按课程去重汇总。"""
    t = _lit(tid)   # 工号是字符串主键, 必须按字符串比较

    course_rows = _qall(f"""
        SELECT c.course_id, c.name, c.capacity, c.semester, c.credits,
               (SELECT COUNT(*) FROM enrollment e
                 WHERE e.course_id = c.course_id) AS enrolled,
               (SELECT COUNT(*) FROM teacher_material m
                 WHERE m.course_id = c.course_id AND m.status='active') AS materials
        FROM course c
        WHERE c.teacher_id = {t}
        ORDER BY c.course_id
    """)

    qa_map = _qa_course_map(tid)
    pairs = _pairs_for_teacher(tid)

    # 教师公共资料的引用次数 (未引用也保留, 便于预警)
    # 只统计 teacher_material: 学生私有资料/笔记的标题不能出现在教师看板里
    materials = _qall(f"""
        SELECT m.course_id, m.title, COUNT(DISTINCT c.qa_id) AS cited
        FROM teacher_material m
        JOIN course co ON co.course_id = m.course_id
        LEFT JOIN qa_citation c
               ON c.source_type='teacher_material' AND c.source_id = m.material_id
        WHERE co.teacher_id = {t} AND m.status='active'
        GROUP BY m.course_id, m.title
        ORDER BY cited ASC, m.title ASC
    """)

    cited_by_course = {}
    for cid, _title, cited in materials:
        if cited > 0:
            cited_by_course[int(cid)] = cited_by_course.get(int(cid), 0) + 1

    courses = []
    for cid, name, capacity, semester, credits, enrolled, mcount in course_rows:
        seen = qa_map.get(int(cid), {"qa": set(), "askers": set()})
        covered = cited_by_course.get(int(cid), 0)
        courses.append({
            "id": int(cid),
            "name": name,
            "capacity": int(capacity),
            "semester": semester,
            "credits": float(credits),
            "enrolled": int(enrolled),
            "materials": int(mcount),
            "questions": len(seen["qa"]),
            "askers": len(seen["askers"]),
            "covered": covered,
            "coverage": round(covered * 100 / mcount) if mcount else 0,
        })

    zero_materials = [
        {"title": title, "course_id": int(cid)}
        for cid, title, cited in materials if cited == 0
    ]
    course_name = {c["id"]: c["name"] for c in courses}
    for m in zero_materials:
        m["course"] = course_name.get(m["course_id"], "未知课程")

    top_materials = [
        {"title": title, "course": course_name.get(int(cid), "未知课程"), "cited": int(cited)}
        for cid, title, cited in sorted(materials, key=lambda x: -int(x[2]))
        if cited > 0
    ][:10]

    top_questions = [
        {"question": q, "count": n}
        for q, n in Counter(q for _qa, q, _asker in pairs).most_common(10)
    ]

    focus_courses = sorted(
        [c for c in courses if c["questions"] > 0],
        key=lambda c: (c["coverage"], -c["questions"]),
    )[:3]

    total_students = _qone(f"""
        SELECT COUNT(DISTINCT student_id) FROM enrollment
        WHERE course_id IN
              (SELECT course_id FROM course WHERE teacher_id = {t})
    """)

    totals = {
        "courses": len(courses),
        "students": int(total_students[0]) if total_students else 0,
        "materials": sum(c["materials"] for c in courses),
        "questions": len(pairs),
        "askers": len({asker for _qa, _q, asker in pairs}),
        "zero_materials": len(zero_materials),
    }

    return {
        "courses": courses,
        "totals": totals,
        "top_questions": top_questions,
        "top_materials": top_materials,
        "zero_materials": zero_materials,
        "focus_courses": focus_courses,
        "has_data": totals["questions"] > 0,
    }
