"""P6 异常测试 · 准备阶段 (运行前 app 必须已停止)

做两件事:
  1. 快照基线: material/note/qa_log 行数、uploads 目录文件数、course2 选课人数
  2. 制造"满员"状态: 把 course2 的 capacity 调成当前 active 选课人数
     让后续 HTTP 用例能真实触发"该课已满 + 事务回滚"
"""
import json
import os

import db

STATE = os.path.join(db.BASE_DIR, "p6_state.json")

with db.conn() as c:
    cur = c.cursor()

    def one(sql):
        cur.execute(sql)
        return cur.fetchone()[0]

    cap_before = one("SELECT capacity FROM course WHERE course_id=2")
    enroll2 = one("SELECT COUNT(*) FROM enrollment WHERE course_id=2 AND status='active'")
    state = {
        "cap2_before": cap_before,
        "material_count": one("SELECT COUNT(*) FROM material"),
        "material_active": one("SELECT COUNT(*) FROM teacher_material WHERE status='active'"),
        "note_count": one("SELECT COUNT(*) FROM note"),
        "qa_count": one("SELECT COUNT(*) FROM qa_log"),
        "enroll2_active": enroll2,
        "frank_in_course2": one(
            "SELECT COUNT(*) FROM enrollment WHERE student_id=7 AND course_id=2 AND status='active'"),
    }

    up_dir = os.path.join(db.BASE_DIR, "uploads")
    state["upload_files"] = len(os.listdir(up_dir)) if os.path.isdir(up_dir) else 0

    # 制造满员: capacity = 当前人数
    cur.execute(f"UPDATE course SET capacity={enroll2} WHERE course_id=2")

with open(STATE, "w", encoding="utf-8") as f:
    json.dump(state, f, ensure_ascii=False, indent=2)

print("[p6_prep] 基线:", json.dumps(state, ensure_ascii=False))
print(f"[p6_prep] course2 capacity: {cap_before} -> {enroll2} (满员)")
db.close()
