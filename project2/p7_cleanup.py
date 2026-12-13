"""P7 测试收尾: 删除测试期间创建的课程及其关联数据 (app 需已停止)."""
import db

with db.conn() as c:
    cur = c.cursor()
    cur.execute("SELECT course_id, name FROM course WHERE name LIKE 'P7测试课程%'")
    rows = cur.fetchall()
    for cid, name in rows:
        cur.execute(f"DELETE FROM doc_chunk WHERE course_id={cid}")
        cur.execute(f"DELETE FROM enrollment WHERE course_id={cid}")
        cur.execute(f"DELETE FROM teacher_material WHERE course_id={cid}")
        cur.execute(f"DELETE FROM student_material WHERE course_id={cid}")
        cur.execute(f"DELETE FROM student_note WHERE course_id={cid}")
        cur.execute(f"DELETE FROM teacher_note WHERE course_id={cid}")
        cur.execute(f"DELETE FROM course WHERE course_id={cid}")
        print(f"[p7_cleanup] 已删除测试课程 #{cid} {name}")
    if not rows:
        print("[p7_cleanup] 无测试课程需要清理")
db.close()
