"""P6 异常测试 · 校验阶段 (运行前 app 必须已停止)

校验异常场景没有造成脏数据, 并恢复 course2 容量.
"""
import json
import os
import sys

import db

STATE = os.path.join(db.BASE_DIR, "p6_state.json")

with open(STATE, encoding="utf-8") as f:
    base = json.load(f)

PASS = 0
FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name}" + (f"  ({extra})" if extra else ""))
    else:
        FAIL += 1
        print(f"  [FAIL] {name}" + (f"  ({extra})" if extra else ""))


with db.conn() as c:
    cur = c.cursor()

    def one(sql):
        cur.execute(sql)
        return cur.fetchone()[0]

    mats = one("SELECT COUNT(*) FROM material")
    mats_active = one("SELECT COUNT(*) FROM teacher_material WHERE status='active'")
    notes = one("SELECT COUNT(*) FROM note")
    qas = one("SELECT COUNT(*) FROM qa_log")
    enroll2 = one("SELECT COUNT(*) FROM enrollment WHERE course_id=2 AND status='active'")
    frank2 = one("SELECT COUNT(*) FROM enrollment WHERE student_id=7 AND course_id=2 AND status='active'")

    up_dir = os.path.join(db.BASE_DIR, "uploads")
    ups = len(os.listdir(up_dir)) if os.path.isdir(up_dir) else 0

    print("== P6 数据一致性校验 ==")
    check("非法/超限上传未写入 material", mats == base["material_count"],
          f"{base['material_count']} -> {mats}")
    check("越权删除未改变资料状态", mats_active == base["material_active"],
          f"active {base['material_active']} -> {mats_active}")
    check("非法上传未留孤儿文件", ups == base["upload_files"],
          f"uploads {base['upload_files']} -> {ups}")
    check("测试笔记已清理", notes == base["note_count"],
          f"{base['note_count']} -> {notes}")
    check("空问题未产生 qa_log", qas == base["qa_count"],
          f"{base['qa_count']} -> {qas}")
    check("满员选课被回滚, 人数不变", enroll2 == base["enroll2_active"],
          f"{base['enroll2_active']} -> {enroll2}")
    check("frank 未混入 course2", frank2 == base["frank_in_course2"],
          f"{frank2}")

    # 恢复容量
    cur.execute(f"UPDATE course SET capacity={base['cap2_before']} WHERE course_id=2")
    print(f"[p6_verify] course2 capacity 已恢复为 {base['cap2_before']}")

print()
print(f"== 校验结果: PASS={PASS}  FAIL={FAIL} ==")
db.close()
sys.exit(0 if FAIL == 0 else 1)
