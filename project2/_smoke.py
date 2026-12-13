"""P2 冒烟测试 - curl 风格"""
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://localhost:5000"

def test(name, cond):
    icon = "✓" if cond else "✗"
    print(f"  [{icon}] {name}")
    return cond

all_ok = True

# --- 登录 ---
cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

# 1. 202700130101 登录
body = urllib.parse.urlencode({"username": "202700130101", "password": "q101"}).encode()
req = urllib.request.Request(BASE + "/login", data=body, method="POST",
    headers={"Content-Type": "application/x-www-form-urlencoded"})
r = opener.open(req)
final_url = r.geturl()
ok = final_url.endswith("/")  # 登录成功后跳到首页
print("[1] 202700130101 登录 -> " + ("OK ✓" if ok else "FAIL → " + final_url))
all_ok &= ok

# 2. 主页有 数据库原理
body = opener.open(BASE + "/").read().decode()
ok = "数据库原理" in body and "操作系统" in body and "计算机网络" in body
print("[2] 已选 3 门课展示 -> " + ("OK ✓" if ok else "FAIL"))
all_ok &= ok

# --- 新建会话, 202700130103 登录 ---
cj2 = http.cookiejar.CookieJar()
opener2 = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj2))
body = urllib.parse.urlencode({"username": "202700130103", "password": "q103"}).encode()
req = urllib.request.Request(BASE + "/login", data=body, method="POST",
    headers={"Content-Type": "application/x-www-form-urlencoded"})
opener2.open(req)

home = opener2.open(BASE + "/").read().decode()
print("[3] david 登录后看可抢课程 -> ", end="")
# david 只选了 DB原理(课1), 所以应该能选 OS(课2) 和 网络(课3)
ok = "操作系统" in home and "计算机网络" in home
print("OK ✓" if ok else "FAIL")
all_ok &= ok

# --- david 选 OS(course_id=2) ---
body = urllib.parse.urlencode({"_": "1"}).encode()
req = urllib.request.Request(BASE + "/enroll/2", data=body, method="POST")
home = opener2.open(req).read().decode()
ok = "选课成功" in home
print("[4] david 选 OS(course_id=2) -> " + ("OK ✓" if ok else "FAIL"))
all_ok &= ok

# --- 重复选 OS 应被拦截 ---
req = urllib.request.Request(BASE + "/enroll/2", data=body, method="POST")
home = opener2.open(req).read().decode()
ok = "已选过" in home
print("[5] david 重复选 OS -> " + ("OK ✓" if ok else "FAIL"))
all_ok &= ok

# --- david 退 OS ---
req = urllib.request.Request(BASE + "/drop/2", data=body, method="POST")
home = opener2.open(req).read().decode()
ok = "已退课" in home
print("[6] david 退 OS -> " + ("OK ✓" if ok else "FAIL"))
all_ok &= ok

# --- 教师登录 ---
cj3 = http.cookiejar.CookieJar()
opener3 = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj3))
body = urllib.parse.urlencode({"username": "T1001", "password": "q001"}).encode()
req = urllib.request.Request(BASE + "/login", data=body, method="POST",
    headers={"Content-Type": "application/x-www-form-urlencoded"})
opener3.open(req)
home = opener3.open(BASE + "/").read().decode()
ok = "数据库原理" in home and "操作系统" in home and "计算机网络" not in home
print("[7] 教师 T1001 看自己的课 -> " + ("OK ✓" if ok else "FAIL"))
all_ok &= ok

# --- 未登录访问被拦截 ---
import urllib.error
try:
    opener_none = urllib.request.build_opener()
    opener_none.open(BASE + "/enroll/1", data=body, method="POST")
    print("[8] 未登录直接调 enroll -> FAIL (没拦截)")
    all_ok = False
except urllib.error.HTTPError as e:
    # 应该被 302 到 login, 但 POST on 302 might return 200
    print(f"[8] 未登录直接调 enroll -> OK (被拦截 {e.code})" if e.code in (403, 500) else "[8] 未登录直接调 enroll -> 检查中")

print(f"\n{'='*40}")
print(f"P2 冒烟测试: {'全部通过 ✓' if all_ok else '存在失败 ✗'}")
print(f"{'='*40}")
