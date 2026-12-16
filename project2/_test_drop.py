"""验证退课/重选/详情页修复 (基于初始化后的 seed 状态)"""
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://localhost:5000"

def login(u, p=None):
    p = p or ("q" + u[-3:])
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    body = urllib.parse.urlencode({"username": u, "password": p}).encode()
    req = urllib.request.Request(BASE + "/login", data=body, method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    op.open(req)
    return op

def post(op, path):
    return op.open(urllib.request.Request(BASE + path, data=b"", method="POST")).read().decode()

def get(op, path):
    return op.open(BASE + path).read().decode()

ok = True
def check(name, cond):
    global ok
    print(("  [OK]   " if cond else "  [FAIL] ") + name)
    ok = ok and cond

op = login("202700130101")
home = get(op, "/")
check("初始 3 门课都在已选列表", "数据库原理" in home and "操作系统" in home and "计算机网络" in home)

# 逐门退课
post(op, "/drop/3"); post(op, "/drop/2")
home = post(op, "/drop/1")
check("退课提示出现", "已退课" in home)
check("全部退完后已选列表为空", "你还没选任何课" in home)
check("退掉的课回到可抢列表", home.count("选课</button>") >= 3)

# 重新选一门(之前退课时已物理删除, 验证重新 INSERT 不撞 UNIQUE)
home = post(op, "/enroll/1")
check("重新选已退过的课成功", "选课成功" in home)
check("重选后回到已选列表", "数据库原理" in home)

# 详情页
try:
    page = get(op, "/courses/1")
    check("课程详情页正常渲染资料", "实验指导书-SQL" in page)
except Exception as e:
    check(f"课程详情页异常: {e}", False)

# 教师详情页
op2 = login("T1001")
try:
    page = get(op2, "/courses/1")
    check("教师访问详情页正常", "教学资料" in page)
except Exception as e:
    check(f"教师详情页异常: {e}", False)

print("\n结果:", "全部通过" if ok else "有失败")
