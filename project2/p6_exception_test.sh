#!/bin/bash
# P6 异常场景演练 (编排: 停 app → 准备满员 → 起 app → 打 HTTP → 停 app → 校验)
# 用法: bash p6_exception_test.sh
set -u
PROJ="/mnt/d/课件报告/大三上/数据库/实验/大实验/project2"
cd "$PROJ" || exit 1
source ~/seekdb-labs/project2/.venv/bin/activate
BASE=http://localhost:5000
PASS=0; FAIL=0
ok(){ PASS=$((PASS+1)); echo "  [PASS] $1"; }
no(){ FAIL=$((FAIL+1)); echo "  [FAIL] $1"; }

login(){  # $1=学号/工号, 密码 = q + 后三位
  local pwd="q${1: -3}"
  rm -f "/tmp/ck_$1.txt"
  curl -s -c "/tmp/ck_$1.txt" -b "/tmp/ck_$1.txt" \
    -d "username=$1&password=$pwd" "$BASE/login" -L -o /dev/null
}
code_of(){ curl -s -o /dev/null -w "%{http_code}" "$@"; }
body_of(){ local out=$1; shift; curl -s -o "$out" -w "%{http_code}" "$@"; }
body_follow(){ local out=$1; shift; curl -s -L -o "$out" -w "%{http_code}" "$@"; }  # 跟随重定向看 flash
expect_txt(){ grep -q "$3" "$2" && ok "$1" || no "$1 (未见「$3」)"; }
expect_code(){ [ "$3" = "$2" ] && ok "$1 ($2)" || no "$1 (期望 $2 实际 $3)"; }

echo "== 0. 停止 app 并准备满员状态 =="
pkill -TERM -f '[p]ython app.py' 2>/dev/null
for _ in $(seq 1 10); do
  pgrep -f '[p]ython app.py' > /dev/null || break
  sleep 1
done
if ! python p6_prep.py; then
  echo "  [WARN] 数据库不可用, 重新初始化 (会重置为 seed 数据)..."
  python init_db.py > /tmp/p6_init.log 2>&1 && python rag_index.py rebuild > /tmp/p6_rebuild.log 2>&1 || {
    echo "  初始化失败"; tail -5 /tmp/p6_init.log; exit 1; }
  python p6_prep.py || { echo "  准备失败"; exit 1; }
fi

echo "== 1. 启动 app =="
python app.py > /tmp/app_p6.log 2>&1 &
APP_PID=$!
for _ in $(seq 1 40); do
  [ "$(code_of "$BASE/login")" = "200" ] && break
  sleep 1
done
[ "$(code_of "$BASE/login")" = "200" ] && echo "  app 就绪 (pid=$APP_PID)" || { echo "  app 启动失败"; tail -5 /tmp/app_p6.log; exit 1; }

# 测试文件
printf "合法测试文件内容" > /tmp/p6_ok.txt
: > /tmp/p6_empty.txt
printf "MZfake" > /tmp/p6_bad.exe
dd if=/dev/zero of=/tmp/p6_big.txt bs=1M count=21 status=none
dd if=/dev/zero of=/tmp/p6_huge.txt bs=1M count=25 status=none

echo "== 2. 未登录访问受限页面 =="
expect_code "未登录访问 /ask 被重定向" 302 "$(code_of "$BASE/ask")"
expect_code "未登录访问课程详情被重定向" 302 "$(code_of "$BASE/courses/1")"

echo "== 3. 角色越权 =="
login 202700130105
s=$(body_of /tmp/p6_r1.html -b /tmp/ck_202700130105.txt -F "file=@/tmp/p6_ok.txt" -F "title=x" "$BASE/courses/3/materials/upload")
expect_code "未选课学生调用上传资料接口被拒" 403 "$s"

login T1001
s=$(body_of /tmp/p6_r2.html -b /tmp/ck_T1001.txt -F "file=@/tmp/p6_ok.txt" -F "title=x" "$BASE/courses/3/materials/upload")
expect_code "教师给非本人课程上传被拒" 403 "$s"

echo "== 4. 文件校验 (上传) =="
login T1001
s=$(body_follow /tmp/p6_f1.html -b /tmp/ck_T1001.txt -F "file=@/tmp/p6_bad.exe" -F "title=x" "$BASE/courses/1/materials/upload")
expect_txt "非法扩展名被拒并说明规则" /tmp/p6_f1.html "不支持的文件类型"

s=$(body_follow /tmp/p6_f2.html -b /tmp/ck_T1001.txt -F "file=@/tmp/p6_empty.txt" -F "title=x" "$BASE/courses/1/materials/upload")
expect_txt "空文件被拒" /tmp/p6_f2.html "文件内容为空"

s=$(body_follow /tmp/p6_f3.html -b /tmp/ck_T1001.txt -F "file=@/tmp/p6_big.txt" -F "title=x" "$BASE/courses/1/materials/upload")
expect_txt "超过 20MB 被拒" /tmp/p6_f3.html "超过 20MB"

s=$(body_of /tmp/p6_f4.html -b /tmp/ck_T1001.txt -F "file=@/tmp/p6_huge.txt" -F "title=x" "$BASE/courses/1/materials/upload")
expect_code "超大请求被 413 拦截 (请求体上限)" 413 "$s"
expect_txt "413 页面说明上限" /tmp/p6_f4.html "20MB"

echo "== 5. 选课异常 =="
login 202700130102
s=$(body_follow /tmp/p6_e1.html -b /tmp/ck_202700130102.txt -d "" "$BASE/enroll/1")
expect_txt "重复选课被拦截" /tmp/p6_e1.html "你已选过该课"

login 202700130105
s=$(body_follow /tmp/p6_e2.html -b /tmp/ck_202700130105.txt -d "" "$BASE/enroll/2")
expect_txt "课程满员被拦截" /tmp/p6_e2.html "该课已满"

echo "== 6. 越权操作他人资源 =="
login T1002
curl -s -b /tmp/ck_T1002.txt -o /tmp/p6_c3.html "$BASE/courses/3"
MURL=$(grep -oE '/materials/[0-9]+/delete' /tmp/p6_c3.html | head -1)
MID=$(echo "$MURL" | grep -oE '[0-9]+')
if [ -n "$MID" ]; then
  login T1001
  s=$(body_of /tmp/p6_o1.html -b /tmp/ck_T1001.txt -X POST "$BASE/materials/$MID/delete")
  expect_code "教师删除他人资料被拒" 403 "$s"

  login 202700130105
  s=$(body_of /tmp/p6_o2.html -b /tmp/ck_202700130105.txt "$BASE/materials/$MID/download")
  expect_code "未选课学生下载资料被拒" 403 "$s"
else
  no "未能从课程页解析出他人资料 ID"
fi

echo "== 7. 笔记归属越权 =="
login 202700130102
s=$(body_of /tmp/p6_n1.html -b /tmp/ck_202700130102.txt \
  --data-urlencode "title=P6越权测试笔记" --data-urlencode "content=临时内容用于越权删除测试" \
  "$BASE/courses/1/notes")
curl -s -b /tmp/ck_202700130102.txt -o /tmp/p6_c1.html "$BASE/courses/1"
NID=$(grep -oE '/notes/[0-9]+/delete' /tmp/p6_c1.html | head -1 | grep -oE '[0-9]+')
if [ -n "$NID" ]; then
  login 202700130103
  s=$(body_of /tmp/p6_n2.html -b /tmp/ck_202700130103.txt -X POST "$BASE/notes/$NID/delete")
  expect_code "他人删除我的笔记被拒" 403 "$s"

  login 202700130102
  s=$(body_of /tmp/p6_n3.html -b /tmp/ck_202700130102.txt -X POST "$BASE/notes/$NID/delete")
  expect_code "本人删除自己的笔记成功" 302 "$s"
else
  no "未能解析出新建笔记 ID"
fi

echo "== 8. 其他边界 =="
login 202700130101
expect_code "访问不存在的课程返回 404" 404 "$(code_of -b /tmp/ck_202700130101.txt "$BASE/courses/999999")"
s=$(body_of /tmp/p6_q.html -b /tmp/ck_202700130101.txt -d "question=" "$BASE/ask")
expect_txt "空问题被拦截" /tmp/p6_q.html "请输入问题"

echo "== 9. 停止 app 并校验数据一致性 =="
kill -TERM "$APP_PID" 2>/dev/null
wait "$APP_PID" 2>/dev/null
sleep 2
python p6_verify.py
V=$?

echo
echo "== HTTP 结果: PASS=$PASS FAIL=$FAIL =="
[ "$FAIL" -eq 0 ] && [ "$V" -eq 0 ] && echo "== P6 全部通过 ✓ ==" || echo "== P6 存在失败项 =="
