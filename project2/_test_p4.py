"""P4 检索管道验证 (独立进程, 运行前必须停掉 app.py)

覆盖:
  1. 嵌入维度与 schema VECTOR(384) 对齐
  2. 全量重建索引 (notes + active materials), 行数核对
  3. 重建幂等 (两次总数一致)
  4. 真实文件抽取 + 索引 (txt)
  5. 权限过滤下推: 选课不同的学生看到不同结果
  6. 私有笔记隔离: 非 owner 检索不到他人 private note
  7. 失效同步: delete_chunks 后检索不到
"""
import os
import db
import rag_index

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


def q1(sql):
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(sql)
        return cur.fetchone()


def qall(sql):
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(sql)
        return cur.fetchall()


print("== P4 检索管道验证 ==")

# 1. 维度对齐
dim = rag_index.EMBEDDING_DIM()
check("嵌入维度 = 384 (与 schema 对齐)", dim == 384, f"dim={dim}")

# 2. 清空 + 全量重建
with db.conn() as c:
    c.cursor().execute("DELETE FROM doc_chunk")
n_notes, n_mats = rag_index.rebuild_all()
total = q1("SELECT COUNT(*) FROM doc_chunk")[0]
check("全量重建后 doc_chunk 行数 = 返回 chunk 数之和",
      total == n_notes + n_mats, f"db={total} ret={n_notes}+{n_mats}")
check("至少索引到 note chunk", n_notes > 0, f"note_chunks={n_notes}")

# 3. 幂等
rag_index.rebuild_all()
total2 = q1("SELECT COUNT(*) FROM doc_chunk")[0]
check("重建幂等 (两次行数一致)", total2 == total, f"{total} -> {total2}")

# 4. 真实文件抽取 + 索引
uploads = os.path.join(db.BASE_DIR, "uploads")
os.makedirs(uploads, exist_ok=True)
txt_path = os.path.join(uploads, "_p4_probe_ZxQ9.txt")
unique = "量子纠缠拓扑绝缘体超导相干态P4MARKER"
with open(txt_path, "w", encoding="utf-8") as f:
    f.write("这是一段用于验证文件抽取的测试文本。" + unique + "。结束。")
rel = os.path.relpath(txt_path, db.BASE_DIR).replace("\\", "/")
mid = None
try:
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(
            f"INSERT INTO teacher_material (course_id, uploader_id, title, description, "
            f"file_path, file_type, file_size, status) "
            f"VALUES (1, 'T1001', 'P4测试资料', 'desc', '{rel}', 'txt', 100, 'active')"
        )
        cur.execute("SELECT LAST_INSERT_ID()")
        mid = cur.fetchone()[0]
    n = rag_index.reindex_material(mid, "teacher")
    check("真实 txt 文件抽取并索引出 chunk", n > 0, f"chunks={n}")
    # 用独特词检索, 确认能命中且 content 含标记
    rows = rag_index.retrieve(("T1001", "teacher"), unique, top_k=3)
    hit = any(unique in (r[3] or "") for r in rows)
    check("按独特语义检索命中新索引资料", hit, f"top3_sources={[(r[0],r[1]) for r in rows]}")
finally:
    # 清理
    if mid:
        rag_index.delete_chunks("teacher_material", mid)
        with db.conn() as c:
            c.cursor().execute(f"DELETE FROM teacher_material WHERE material_id={mid}")
    if os.path.exists(txt_path):
        os.remove(txt_path)

# 5 & 6. 权限隔离 —— 先看当前数据状态
print("-- 当前用户与选课 --")
users = {r[0]: (r[0], r[1], r[2]) for r in qall("SELECT username, role, real_name FROM account ORDER BY username")}
for u in users.values():
    print("   user", u)
enrolls = qall("SELECT student_id, course_id, status FROM enrollment ORDER BY student_id, course_id")
for e in enrolls:
    print("   enroll", e)

# 找两个选课集合不同的学生
def courses_of(sid):
    return set(r[1] for r in enrolls if r[0] == sid and r[2] == "active")

students = [u for u in users.values() if u[1] == "student"]
# 选课程数不同的两个
students.sort(key=lambda u: -len(courses_of(u[0])))
sA = students[0]
sB = students[-1]
cA, cB = courses_of(sA[0]), courses_of(sB[0])
print(f"-- 隔离对比: {sA[1]}(课={sorted(cA)}) vs {sB[1]}(课={sorted(cB)}) --")
check("两学生选课集合不同 (测试前提)", cA != cB, f"{sorted(cA)} vs {sorted(cB)}")

query = "数据库 索引 事务 进程"
rA = rag_index.retrieve(sA, query, top_k=10)
rB = rag_index.retrieve(sB, query, top_k=10)
print(f"   {sA[1]} 命中 {len(rA)} 条, {sB[1]} 命中 {len(rB)} 条")

# 每个学生的结果必须满足: (course 属于自己已选 且 visibility='course') OR (自己的 private note)
def ok(user, row):
    uid, role = user[0], user[2]
    # retrieve() 现返回 10 列 (混合检索得分/距离在后两列), 前 7 列语义固定
    src, sid, idx, content, owner, cid, vis = row[:7]
    if vis == "private":
        return owner == uid
    return cid in courses_of(uid)

leakA = [r for r in rA if not ok(sA, r)]
leakB = [r for r in rB if not ok(sB, r)]
check(f"{sA[1]} 结果无越权", not leakA, f"越权={len(leakA)}")
check(f"{sB[1]} 结果无越权", not leakB, f"越权={len(leakB)}")

# 若 sB 课少, 验证 sB 看不到 sA 独有课程的公开资料
onlyA = cA - cB
if onlyA and rA:
    # 用 sA 独有课程里的一篇资料标题做查询, 避免宽泛问题被其他课程的 TopK 淹没
    target = q1(
        "SELECT title FROM teacher_material WHERE status='active' AND course_id IN ("
        + ",".join(str(x) for x in sorted(onlyA))
        + ") ORDER BY material_id LIMIT 1")
    rA_only = rag_index.retrieve(sA, target[0], top_k=10) if target else []
    a_has_only = any(r[5] in onlyA and r[6] == "course" for r in rA_only)
    # 只看公开资料 (private 笔记 owner 可见, 与选课无关, 不算越权)
    b_has_only = any(r[5] in onlyA and r[6] != "private" for r in rB)
    check(f"{sA[1]} 能看到自己独有课({sorted(onlyA)})的资料", a_has_only)
    check(f"{sB[1]} 看不到他人独有课的公开资料", not b_has_only)

# 6. 私有笔记隔离
notes = qall("SELECT note_id, student_id, course_id, title FROM student_note ORDER BY note_id")
if notes:
    nid, owner, cid, title = notes[0]
    owner_user = users[owner]
    # 另一个学生 (非 owner)
    others = [u for u in students if u[0] != owner]
    other = others[0]
    r_owner = rag_index.retrieve(owner_user, title or "笔记", top_k=10)
    r_other = rag_index.retrieve(other, title or "笔记", top_k=10)
    owner_sees = any(r[0] == "student_note" and r[1] == nid for r in r_owner)
    other_sees = any(r[0] == "student_note" and r[1] == nid for r in r_other)
    check(f"笔记 owner({owner_user[1]}) 能搜到自己的笔记", owner_sees)
    check(f"他人({other[1]}) 搜不到该私有笔记", not other_sees,
          f"other 命中来源={[(r[0],r[1]) for r in r_other]}")
else:
    print("   (无笔记, 跳过私有隔离)")

# 7. 失效同步
if notes:
    nid = notes[0][0]
    before = q1(f"SELECT COUNT(*) FROM doc_chunk WHERE source_type='student_note' AND source_id={nid}")[0]
    rag_index.delete_chunks("student_note", nid)
    after = q1(f"SELECT COUNT(*) FROM doc_chunk WHERE source_type='student_note' AND source_id={nid}")[0]
    check("delete_chunks 后该源 chunk 清零", before > 0 and after == 0, f"{before}->{after}")
    # 恢复
    rag_index.reindex_note(nid, "student")

print()
print(f"== 结果: PASS={PASS}  FAIL={FAIL} ==")
db.close()  # 显式落盘, 供后续进程/调试使用
