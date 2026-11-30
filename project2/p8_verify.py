"""P8 收尾: 校验私有资料删除后 chunk 清零, 并清理测试数据 (app 需已停止)."""
import os

import db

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
    cur.execute("SELECT material_id, status, visibility, uploader_id FROM material "
                "WHERE title LIKE 'P8%'")
    rows = cur.fetchall()
    check("测试资料已入库且为私有", len(rows) == 1 and rows[0][1] == "deleted"
          and rows[0][2] == "private", f"{rows}")

    if rows:
        mid = rows[0][0]
        cur.execute(f"SELECT COUNT(*) FROM doc_chunk WHERE source_type='material' AND source_id={mid}")
        n = cur.fetchone()[0]
        check("删除后向量分块已清理", n == 0, f"chunk={n}")

        # 清理: 删除分块/引用/资料行与上传文件
        cur.execute("SELECT file_path FROM material WHERE material_id=%s" % mid)
        fp = cur.fetchone()[0]
        cur.execute(f"DELETE FROM qa_citation WHERE source_type='material' AND source_id={mid}")
        cur.execute(f"DELETE FROM doc_chunk WHERE source_type='material' AND source_id={mid}")
        cur.execute(f"DELETE FROM material WHERE material_id={mid}")
        p = fp if os.path.isabs(fp) else os.path.join(db.BASE_DIR, fp)
        if os.path.exists(p):
            os.remove(p)
            print(f"[p8_verify] 已删除上传文件 {fp}")
        print(f"[p8_verify] 已清理测试资料 #{mid}")

    # 清理测试问答日志
    cur.execute("DELETE FROM qa_citation WHERE qa_id IN "
                "(SELECT qa_id FROM qa_log WHERE question LIKE 'P8MARKER%')")
    cur.execute("DELETE FROM qa_log WHERE question LIKE 'P8MARKER%'")
    print("[p8_verify] 已清理 P8 测试问答")

print()
print(f"== 校验结果: PASS={PASS}  FAIL={FAIL} ==")
db.close()
