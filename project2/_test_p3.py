"""P3 测试: 资料上传/下载/删除 + 笔记 + 越权拦截"""
import urllib.request, urllib.parse, http.cookiejar, uuid, os, tempfile

BASE = "http://localhost:5000"
ok = True

def check(name, cond):
    global ok
    print(("  [OK]   " if cond else "  [FAIL] ") + name)
    ok = ok and cond

def login(u, p=None):
    p = p or ("q" + u[-3:])
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    body = urllib.parse.urlencode({"username": u, "password": p}).encode()
    op.open(urllib.request.Request(BASE + "/login", data=body, method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"}))
    return op

def request(op, path, data=b"", ctype=None, method="POST"):
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if ctype:
        req.add_header("Content-Type", ctype)
    try:
        r = op.open(req)
        return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()

def upload(op, path, filename, content=b"hello p3 test", title="P3测试资料"):
    boundary = "----b" + uuid.uuid4().hex
    parts = []
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"title\"\r\n\r\n{title}\r\n".encode())
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"description\"\r\n\r\nP3 desc\r\n".encode())
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
        f"Content-Type: application/octet-stream\r\n\r\n".encode() + content + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return request(op, path, b"".join(parts), f"multipart/form-data; boundary={boundary}")

teacher = login("T1001")
student = login("202700130101")     # 选了课 1,2,3
outsider = login("202700130105")    # 只选课 1

# 1. 教师给自己课程上传
st, _ = upload(teacher, "/courses/1/materials/upload", "p3_note.txt")
check("教师给自教课程上传资料", st in (200, 302))

page = request(student, "/courses/1", method="GET")[1].decode()
check("上传后学生能看到新资料", "P3测试资料" in page)

# 2. 教师给别人的课程上传 -> 403
st, _ = upload(teacher, "/courses/3/materials/upload", "x.txt")
check("教师给非自教课程上传被拒 (403)", st == 403)

# 3. 非法文件类型
st, _ = upload(teacher, "/courses/1/materials/upload", "evil.exe")
page = request(teacher, "/courses/1", method="GET")[1].decode()
check("不支持的文件类型未入库", "evil.exe" not in page)

# 4. 已选学生可下载
page = request(student, "/courses/1", method="GET")[1].decode()
import re
mids = [int(x) for x in re.findall(r"/materials/(\d+)/download", page)]
st, _ = request(student, f"/materials/{mids[0]}/download", method="GET")
check("已选学生下载资料 200", st == 200)

# 5. 未选课学生下载 -> 403 (用课程2的资料)
page2 = request(student, "/courses/2", method="GET")[1].decode()
mids2 = [int(x) for x in re.findall(r"/materials/(\d+)/download", page2)]
# frank 没选课程2
st, _ = request(outsider, f"/materials/{mids2[0]}/download", method="GET")
check("未选课学生下载被拒 (403)", st == 403)

# 6. 学生写笔记
st, body = request(student, "/courses/1/notes", urllib.parse.urlencode(
    {"title": "P3我的笔记", "content": "这是一条测试笔记内容"}).encode(),
    "application/x-www-form-urlencoded")
check("学生在已选课程写笔记", st in (200, 302))
page = request(student, "/courses/1", method="GET")[1].decode()
check("笔记出现在课程页", "P3我的笔记" in page)

nid = int(re.findall(r"/notes/(\d+)/delete", page)[0])

# 7. 别人删我的笔记 -> 403
st, _ = request(outsider, f"/notes/{nid}/delete")
check("他人删除我的笔记被拒 (403)", st == 403)

# 8. 我自己删笔记 -> 302
st, body = request(student, f"/notes/{nid}/delete")
check("本人删除笔记", st in (200, 302))

# 9. 未选课学生写笔记 -> 403
st, body = request(outsider, "/courses/2/notes", urllib.parse.urlencode(
    {"title": "越权", "content": "越权"}).encode(), "application/x-www-form-urlencoded")
check("未选课学生写笔记被拒 (403)", st == 403)

# 10. 教师删除资料 -> 软删除
page = request(teacher, "/courses/1", method="GET")[1].decode()
del_ids = [int(x) for x in re.findall(r"/materials/(\d+)/delete", page)]
st, _ = request(teacher, f"/materials/{del_ids[0]}/delete")
check("教师删除自教课程资料", st in (200, 302))

st, _ = request(student, f"/materials/{del_ids[0]}/download", method="GET")
check("已删除资料下载 404", st == 404)

print("\n结果:", "全部通过" if ok else "有失败")
