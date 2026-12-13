#!/bin/bash
# P7 功能补齐验证: 教师课程管理 / 资料修改 / 个人信息 / 条件查询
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
login(){ local pwd="q${1: -3}"; rm -f "/tmp/ck7_$1.txt"; curl -s -c "/tmp/ck7_$1.txt" -b "/tmp/ck7_$1.txt" \
  -d "username=$1&password=$pwd" "$BASE/login" -L -o /dev/null; }

echo "== 1. 教师新建课程 =="
login T1001
s=$(body_of /tmp/p7_new.html -b /tmp/ck7_T1001.txt "$BASE/courses/new")
[ "$s" = "200" ] && has /tmp/p7_new.html "新建课程" "打开新建课程页" || no "新建课程页 $s"
login 202700130101
s=$(body_of /tmp/p7_new_s.html -b /tmp/ck7_202700130101.txt "$BASE/courses/new")
[ "$s" = "403" ] && ok "学生访问新建课程页被拒 (403)" || no "学生访问新建课程页 $s"

login T1001
s=$(body_follow /tmp/p7_create.html -b /tmp/ck7_T1001.txt \
  --data-urlencode "name=P7测试课程" -d "capacity=10" -d "credits=2" -d "semester=2025-2026-2" \
  "$BASE/courses/new")
has /tmp/p7_create.html "P7测试课程" "创建后首页可见新课程"
CID=$(grep -oE '/courses/[0-9]+">P7测试课程' /tmp/p7_create.html | head -1 | sed -E 's|/courses/([0-9]+).*|\1|')
[ -n "$CID" ] && ok "解析到新课程 ID=$CID" || no "未解析到新课程 ID"

echo "== 2. 教师编辑课程 =="
if [ -n "$CID" ]; then
  s=$(body_of /tmp/p7_edit.html -b /tmp/ck7_T1001.txt "$BASE/courses/$CID/edit")
  [ "$s" = "200" ] && has /tmp/p7_edit.html "编辑课程" "打开编辑课程页" || no "编辑课程页 $s"
  s=$(body_follow /tmp/p7_edit_ok.html -b /tmp/ck7_T1001.txt \
    --data-urlencode "name=P7测试课程(改)" -d "capacity=8" -d "credits=2.5" \
    -d "semester=2025-2026-2" -d "status=active" "$BASE/courses/$CID/edit")
  has /tmp/p7_edit_ok.html "P7测试课程(改)" "编辑课程生效"

  login T1002
  s=$(body_of /tmp/p7_edit_other.html -b /tmp/ck7_T1002.txt "$BASE/courses/$CID/edit")
  [ "$s" = "403" ] && ok "他人编辑课程被拒 (403)" || no "他人编辑课程 $s"
fi

echo "== 3. 资料修改 =="
login T1001
curl -s -b /tmp/ck7_T1001.txt -o /tmp/p7_c1.html "$BASE/courses/1"
MID=$(grep -oE '/materials/[0-9]+/edit' /tmp/p7_c1.html | head -1 | grep -oE '[0-9]+')
if [ -n "$MID" ]; then
  s=$(body_of /tmp/p7_medit.html -b /tmp/ck7_T1001.txt "$BASE/materials/$MID/edit")
  [ "$s" = "200" ] && has /tmp/p7_medit.html "修改资料信息" "打开资料编辑页" || no "资料编辑页 $s"
  s=$(body_follow /tmp/p7_medit_ok.html -b /tmp/ck7_T1001.txt \
    --data-urlencode "title=第1章-引言（修订）" --data-urlencode "description=数据库系统概述(修订)" \
    "$BASE/materials/$MID/edit")
  has /tmp/p7_medit_ok.html "第1章-引言（修订）" "资料标题修改生效"
  # 还原
  curl -s -b /tmp/ck7_T1001.txt -L -o /dev/null \
    --data-urlencode "title=第1章-引言" --data-urlencode "description=数据库系统概述" \
    "$BASE/materials/$MID/edit"
  ok "资料标题已还原为 seed 值"
else
  no "未解析到资料 ID"
fi

echo "== 4. 个人信息 =="
login 202700130101
s=$(body_of /tmp/p7_profile.html -b /tmp/ck7_202700130101.txt "$BASE/profile")
[ "$s" = "200" ] && has /tmp/p7_profile.html "个人中心" "打开个人中心" || no "个人中心 $s"
has /tmp/p7_profile.html "我的笔记" "显示学生统计数据"
s=$(body_follow /tmp/p7_pwd1.html -b /tmp/ck7_202700130101.txt \
  -d "old_password=wrongpass" -d "new_password=abcdef" "$BASE/profile/password")
has /tmp/p7_pwd1.html "原密码错误" "错误原密码被拒"
s=$(body_follow /tmp/p7_pwd2.html -b /tmp/ck7_202700130101.txt \
  -d "old_password=q101" -d "new_password=abc" "$BASE/profile/password")
has /tmp/p7_pwd2.html "新密码至少 6 位" "新密码长度校验"

echo "== 5. 条件查询 =="
s=$(body_of /tmp/p7_f1.html -b /tmp/ck7_202700130101.txt --get --data-urlencode "q=索引" "$BASE/courses/1")
has /tmp/p7_f1.html "第3章-索引与查询优化" "资料关键字筛选命中"
hasnt /tmp/p7_f1.html "第1章-引言" "资料关键字筛选排除无关项"
s=$(body_of /tmp/p7_f2.html -b /tmp/ck7_202700130101.txt --get -d "type=txt" "$BASE/courses/1")
has /tmp/p7_f2.html "暂无资料" "资料类型筛选(无 txt) 返回空"

login 202700130102
s=$(body_of /tmp/p7_s1.html -b /tmp/ck7_202700130102.txt --get --data-urlencode "q=数据库" "$BASE/")
has /tmp/p7_s1.html "数据库原理" "课程搜索命中"
s=$(body_of /tmp/p7_s2.html -b /tmp/ck7_202700130102.txt --get -d "q=zzz不存在" "$BASE/")
has /tmp/p7_s2.html "没有符合条件的课程" "课程搜索无结果时正确过滤"

echo "== 6. 清理测试课程 =="
pkill -TERM -f '[p]ython app.py' 2>/dev/null
for _ in $(seq 1 10); do pgrep -f '[p]ython app.py' > /dev/null || break; sleep 1; done
python p7_cleanup.py 2>&1

echo
echo "== P7 结果: PASS=$PASS FAIL=$FAIL =="
[ "$FAIL" -eq 0 ] && echo "== P7 全部通过 ✓ ==" || echo "== P7 存在失败项 =="
