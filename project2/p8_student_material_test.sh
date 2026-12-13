#!/bin/bash
# P8 学生私有学习资料: 上传/可见性/下载隔离/问答检索隔离/修改/删除
set -u
PROJ="/mnt/d/课件报告/大三上/数据库/实验/大实验/project2"
cd "$PROJ" || exit 1
source ~/seekdb-labs/project2/.venv/bin/activate
BASE=http://localhost:5000
PASS=0; FAIL=0
ok(){ PASS=$((PASS+1)); echo "  [PASS] $1"; }
no(){ FAIL=$((FAIL+1)); echo "  [FAIL] $1"; }
code_of(){ curl -s -o /dev/null -w "%{http_code}" "$@"; }
body_of(){ local out=$1; shift; curl -s -o "$out" -w "%{http_code}" "$@"; }
body_follow(){ local out=$1; shift; curl -s -L -o "$out" -w "%{http_code}" "$@"; }
has(){ grep -q "$2" "$1" && ok "$3" || no "$3"; }
hasnt(){ grep -q "$2" "$1" && no "$3" || ok "$3"; }
login(){ local pwd="q${1: -3}"; rm -f "/tmp/ck8_$1.txt"; curl -s -c "/tmp/ck8_$1.txt" -b "/tmp/ck8_$1.txt" \
  -d "username=$1&password=$pwd" "$BASE/login" -L -o /dev/null; }

printf "P8私有资料内容\n事务隔离级别包括读未提交、读已提交、可重复读、串行化。\nP8MARKER 唯一标记词。" > /tmp/p8_note.txt

echo "== 1. 已选课学生上传私有资料 =="
login 202700130101
s=$(body_follow /tmp/p8_up.html -b /tmp/ck8_202700130101.txt \
  -F "file=@/tmp/p8_note.txt" -F "title=P8我的复习资料" -F "description=事务隔离级别整理" \
  "$BASE/courses/1/materials/upload")
has /tmp/p8_up.html "P8我的复习资料" "上传后课程页显示我的学习资料"
has /tmp/p8_up.html "资料上传成功" "上传成功提示"
MID=$(curl -s -b /tmp/ck8_202700130101.txt "$BASE/courses/1" | grep -oE '/materials/[0-9]+/download' | grep -oE '[0-9]+' | sort -n | tail -1)
[ -n "$MID" ] && ok "私有资料 ID=$MID" || no "未解析到私有资料 ID"

echo "== 2. 未选课学生上传被拒 =="
login 202700130105
s=$(body_of /tmp/p8_up_f.html -b /tmp/ck8_202700130105.txt \
  -F "file=@/tmp/p8_note.txt" -F "title=x" "$BASE/courses/3/materials/upload")
[ "$s" = "403" ] && ok "未选课学生上传被拒 (403)" || no "未选课学生上传 $s"

echo "== 3. 私有资料隔离 =="
login 202700130102
s=$(body_of /tmp/p8_c1.html -b /tmp/ck8_202700130102.txt "$BASE/courses/1")
hasnt /tmp/p8_c1.html "P8我的复习资料" "同课其他学生看不到私有资料"
if [ -n "$MID" ]; then
  s=$(body_of /tmp/p8_dl_c.html -b /tmp/ck8_202700130102.txt "$BASE/materials/$MID/download")
  [ "$s" = "403" ] && ok "他人下载私有资料被拒 (403)" || no "他人下载私有资料 $s"
  login 202700130101
  s=$(body_of /tmp/p8_dl_a.html -b /tmp/ck8_202700130101.txt "$BASE/materials/$MID/download")
  [ "$s" = "200" ] && ok "本人下载私有资料成功" || no "本人下载私有资料 $s"
fi

echo "== 4. 问答检索隔离 =="
login 202700130101
resp=$(curl -s -b /tmp/ck8_202700130101.txt --data-urlencode "question=P8MARKER 唯一标记词对应什么内容" "$BASE/ask")
echo "$resp" | grep -q "P8我的复习资料" && ok "本人问答可检索到私有资料" || no "本人问答未命中私有资料"
login 202700130102
resp=$(curl -s -b /tmp/ck8_202700130102.txt --data-urlencode "question=P8MARKER 唯一标记词对应什么内容" "$BASE/ask")
echo "$resp" | grep -q "P8我的复习资料" && no "他人问答检索到了私有资料" || ok "他人问答检索不到私有资料"

echo "== 5. 修改与删除 =="
login 202700130101
if [ -n "$MID" ]; then
  s=$(body_follow /tmp/p8_edit.html -b /tmp/ck8_202700130101.txt \
    --data-urlencode "title=P8我的复习资料(修订)" --data-urlencode "description=已修订" \
    "$BASE/materials/$MID/edit")
  has /tmp/p8_edit.html "P8我的复习资料(修订)" "学生可修改自己的私有资料"
  s=$(body_follow /tmp/p8_del.html -b /tmp/ck8_202700130101.txt -d "" "$BASE/materials/$MID/delete")
  hasnt /tmp/p8_del.html "P8我的复习资料(修订)" "删除后私有资料不再显示"
fi

echo "== 6. 停服校验索引清理 =="
pkill -TERM -f '[p]ython app.py' 2>/dev/null
for _ in $(seq 1 10); do pgrep -f '[p]ython app.py' > /dev/null || break; sleep 1; done
python p8_verify.py 2>&1

echo
echo "== P8 结果: PASS=$PASS FAIL=$FAIL =="
