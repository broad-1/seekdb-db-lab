"""P9 并发验证：数据库行锁（方案 B）.

在独立临时库里跑，不碰演示库。验证五件事：
  1. 同一门课最后一个名额：两个学生并发选课，恰好 1 人成功，不超卖。
  2. 同一个学生同一学期学分上限：并发选两门课，恰好 1 人成功，总学分不超 20。
  3. 不同行互不阻塞：事务 A 锁课程 A 时，另一个连接能立刻锁课程 B、也能读表。
  4. 同一行会阻塞：第二个事务锁同一课程行时，必须等第一个事务 COMMIT。
  5. 容量编辑与退课回归：缩容量不能低于已选人数，退课后名额释放。

运行（WSL）:
    source ~/seekdb-labs/project2/.venv/bin/activate
    cd /mnt/d/课件报告/大三上/数据库/实验/大实验/project2
    python verify_row_lock.py
"""
import http.cookiejar
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEST_DB_DIR = os.path.expanduser("~/seekdb-labs/project2/data/verify_row_lock.db")

# 必须在 import db 之前设置，让 db / app / init_db 都指向临时库
os.environ["SEEKDB_DB_DIR"] = TEST_DB_DIR
os.environ.setdefault("APP_SECRET_KEY", "verify-row-lock")

import db  # noqa: E402


def run_init_db():
    """用临时库跑一遍 init_db.py（建表 + seed）。"""
    env = os.environ.copy()
    subprocess.run(
        [sys.executable, os.path.join(BASE_DIR, "init_db.py")],
        cwd=BASE_DIR, env=env, check=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
    )


def sql_one(sql):
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(sql)
        return cur.fetchone()


def create_course(name, capacity, credits, semester):
    with db.conn() as c:
        cur = c.cursor()
        cur.execute(
            "INSERT INTO course (name, teacher_id, capacity, credits, semester, status) "
            f"VALUES ('{name}', 'T1001', {capacity}, {credits}, '{semester}', 'active')")
        cur.execute("SELECT LAST_INSERT_ID()")
        return cur.fetchone()[0]


def cleanup_courses(course_ids):
    with db.conn() as c:
        cur = c.cursor()
        for cid in course_ids:
            cur.execute(f"DELETE FROM enrollment WHERE course_id={cid}")
            cur.execute(f"DELETE FROM enroll_log WHERE course_id={cid}")
            cur.execute(f"DELETE FROM course WHERE course_id={cid}")


class Client:
    """极简 HTTP 客户端：自己带 cookie，模拟一个浏览器会话。"""

    def __init__(self, base):
        self.base = base
        jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar))

    def post(self, path, data=None):
        body = urllib.parse.urlencode(data or {}).encode()
        req = urllib.request.Request(self.base + path, data=body, method="POST")
        with self.opener.open(req, timeout=30) as resp:
            return resp.read().decode("utf-8", "replace")


def login(base, username):
    client = Client(base)
    html = client.post("/login/student", {
        "username": username,
        "password": "q" + username[-3:],
    })
    if "欢迎" not in html:
        raise RuntimeError(f"{username} 登录失败")
    return client


def login_teacher(base, username):
    client = Client(base)
    html = client.post("/login/teacher", {
        "username": username,
        "password": "q" + username[-3:],
    })
    if "欢迎" not in html:
        raise RuntimeError(f"{username} 登录失败")
    return client


def test_last_seat(base):
    cid = create_course("verify_last_seat", 1, 1.0, "2099-2100-1")
    try:
        clients = [login(base, "202700130110"), login(base, "202700130111")]
        barrier = threading.Barrier(2)
        result = {}

        def worker(i):
            barrier.wait()
            result[i] = clients[i].post(f"/enroll/{cid}")

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        success = sum("选课成功" in h for h in result.values())
        full = sum("该课已满" in h for h in result.values())
        count = sql_one(
            f"SELECT COUNT(*) FROM enrollment WHERE course_id={cid} AND status='active'")[0]
        ok = success == 1 and full == 1 and count == 1
        return ok, f"成功={success}, 已满={full}, 实际人数={count}"
    finally:
        cleanup_courses([cid])


def test_credit_cap(base):
    cid_a = create_course("verify_credit_a", 5, 15.0, "2099-2100-2")
    cid_b = create_course("verify_credit_b", 5, 10.0, "2099-2100-2")
    try:
        clients = [login(base, "202700130112"), login(base, "202700130112")]
        barrier = threading.Barrier(2)
        result = {}

        def worker(i, cid):
            barrier.wait()
            result[i] = clients[i].post(f"/enroll/{cid}")

        threads = [
            threading.Thread(target=worker, args=(0, cid_a)),
            threading.Thread(target=worker, args=(1, cid_b)),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        success = sum("选课成功" in h for h in result.values())
        over = sum("超过每学期" in h for h in result.values())
        total = sql_one("""
            SELECT COALESCE(SUM(c.credits), 0)
            FROM enrollment e
            JOIN course c ON e.course_id = c.course_id
            WHERE e.student_id = '202700130112' AND e.status = 'active'
              AND c.status = 'active' AND c.semester = '2099-2100-2'
        """)[0]
        ok = success == 1 and over == 1 and float(total) <= 20.0
        return ok, f"成功={success}, 超限={over}, 该学期总学分={total}"
    finally:
        cleanup_courses([cid_a, cid_b])


def test_different_rows_parallel():
    """锁 A 行时，另一个连接应能立刻进连接、锁 B 行、读表。"""
    cid_a = create_course("verify_parallel_a", 10, 1.0, "2099-2100-3")
    cid_b = create_course("verify_parallel_b", 10, 1.0, "2099-2100-3")
    locked = threading.Event()
    release = threading.Event()

    def holder():
        with db.conn() as c:
            cur = c.cursor()
            cur.execute("BEGIN")
            cur.execute(
                f"SELECT course_id FROM course WHERE course_id={cid_a} FOR UPDATE")
            cur.fetchone()
            locked.set()
            release.wait(10)
            cur.execute("COMMIT")

    t = threading.Thread(target=holder)
    try:
        t.start()
        if not locked.wait(5):
            return False, "持有锁的线程没有按时就绪"

        t0 = time.time()
        with db.conn() as c:
            entered = time.time()
            cur = c.cursor()
            cur.execute("BEGIN")
            cur.execute(
                f"SELECT course_id FROM course WHERE course_id={cid_b} FOR UPDATE")
            cur.fetchone()
            acquired = time.time()
            cur.execute("COMMIT")

        read_start = time.time()
        sql_one("SELECT COUNT(*) FROM course")
        read_cost = time.time() - read_start

        enter_cost = entered - t0
        lock_cost = acquired - entered
        ok = enter_cost < 0.5 and lock_cost < 0.5 and read_cost < 0.5
        return ok, (f"进入连接={enter_cost:.2f}s, 锁不同行={lock_cost:.2f}s, "
                    f"无锁读表={read_cost:.2f}s")
    finally:
        release.set()
        t.join(timeout=5)
        cleanup_courses([cid_a, cid_b])


def test_same_row_blocks():
    """两个事务锁同一课程行，第二个必须等第一个 COMMIT。"""
    cid = create_course("verify_same_row", 10, 1.0, "2099-2100-4")
    locked = threading.Event()

    def holder():
        with db.conn() as c:
            cur = c.cursor()
            cur.execute("BEGIN")
            cur.execute(
                f"SELECT course_id FROM course WHERE course_id={cid} FOR UPDATE")
            cur.fetchone()
            locked.set()
            time.sleep(0.8)
            cur.execute("COMMIT")

    t = threading.Thread(target=holder)
    try:
        t.start()
        if not locked.wait(5):
            return False, "持有锁的线程没有按时就绪"

        t0 = time.time()
        with db.conn() as c:
            cur = c.cursor()
            cur.execute("BEGIN")
            cur.execute(
                f"SELECT course_id FROM course WHERE course_id={cid} FOR UPDATE")
            cur.fetchone()
            cur.execute("COMMIT")
        wait = time.time() - t0

        ok = wait >= 0.5
        return ok, f"第二个事务等了 {wait:.2f}s（预期 >= 0.5s）"
    finally:
        t.join(timeout=5)
        cleanup_courses([cid])


def test_edit_and_drop(base):
    """课程容量编辑与退课也走同一套行锁，顺便做回归。"""
    cid = create_course("verify_edit_drop", 2, 1.0, "2099-2100-5")
    try:
        teacher = login_teacher(base, "T1001")
        s1 = login(base, "202700130113")
        s2 = login(base, "202700130114")
        ok_enroll = "选课成功" in s1.post(f"/enroll/{cid}")
        ok_enroll = ok_enroll and "选课成功" in s2.post(f"/enroll/{cid}")

        # 已选 2 人，容量改成 1 应被拒绝
        html = teacher.post(f"/courses/{cid}/edit", {
            "name": "verify_edit_drop", "capacity": "1", "credits": "1.0",
            "semester": "2099-2100-5", "status": "active"})
        ok_reject = "容量不能小于当前已选人数" in html

        # 容量改成 5 应成功
        html = teacher.post(f"/courses/{cid}/edit", {
            "name": "verify_edit_drop", "capacity": "5", "credits": "1.0",
            "semester": "2099-2100-5", "status": "active"})
        ok_edit = "课程信息已更新" in html
        cap = sql_one(f"SELECT capacity FROM course WHERE course_id={cid}")[0]

        # 两人都退课后 active 记录应为 0
        html = s1.post(f"/drop/{cid}")
        ok_drop = "已退课" in html
        ok_drop = ok_drop and "已退课" in s2.post(f"/drop/{cid}")
        active = sql_one(
            f"SELECT COUNT(*) FROM enrollment WHERE course_id={cid} AND status='active'")[0]

        ok = (ok_enroll and ok_reject and ok_edit and ok_drop
              and int(cap) == 5 and int(active) == 0)
        return ok, (f"选课={ok_enroll}, 缩容量被拒={ok_reject}, 扩容量={ok_edit}, "
                    f"退课={ok_drop}, capacity={cap}, active={active}")
    finally:
        cleanup_courses([cid])


def main():
    run_init_db()
    # 重新初始化数据库连接，因为 run_init_db() 重建了数据库文件
    db.close()
    db.init()
    import app as appmod
    from werkzeug.serving import make_server

    port = 5057
    server = make_server("127.0.0.1", port, appmod.app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    time.sleep(0.5)
    base = f"http://127.0.0.1:{port}"

    tests = [
        ("同一课程最后名额", lambda: test_last_seat(base)),
        ("同学期学分上限", lambda: test_credit_cap(base)),
        ("不同行并行", test_different_rows_parallel),
        ("同一行阻塞", test_same_row_blocks),
        ("容量编辑与退课", lambda: test_edit_and_drop(base)),
    ]

    all_ok = True
    try:
        for name, fn in tests:
            ok, detail = fn()
            all_ok = all_ok and ok
            print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    finally:
        server.shutdown()
        db.close()
        if os.path.isdir(TEST_DB_DIR):
            shutil.rmtree(TEST_DB_DIR, ignore_errors=True)
        elif os.path.exists(TEST_DB_DIR):
            os.remove(TEST_DB_DIR)

    print("\n结果:", "全部通过" if all_ok else "存在失败项")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
