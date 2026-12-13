-- ============================================================
-- 题目二 · 关键业务 SQL 与统计查询（演示/答辩用）
-- 说明: 本项目运行时不依赖本文件, 业务 SQL 内嵌在 app.py 中;
--       本文件用于集中展示建表之外的查询能力: 多表关联、分组统计、
--       条件查询、事务、约束校验与向量检索。
-- 数据库: project2 (SeekDB, MySQL 兼容语法)
-- 账号体系: account(超类) + student / teacher(子类)
-- 资料/笔记: teacher_material、student_material、student_note、teacher_note 四张表
-- ============================================================

-- ------------------------------------------------------------
-- 一、多表关联查询
-- ------------------------------------------------------------

-- 1. 某学生已选课程及授课教师（enrollment → course → account 三表关联）
SELECT c.course_id, c.name, c.credits, a.real_name AS teacher, e.enrolled_at
FROM enrollment e
JOIN course c  ON e.course_id = c.course_id
JOIN account a ON c.teacher_id = a.username
WHERE e.student_id = '202700130101' AND e.status = 'active'
ORDER BY c.course_id;

-- 2. 某教师所授课程的公共资料（teacher_material）
SELECT m.material_id, c.name AS course, m.title, m.file_type,
       ROUND(m.file_size / 1024, 1) AS size_kb, m.created_at
FROM teacher_material m
JOIN course c ON m.course_id = c.course_id
WHERE c.teacher_id = 'T1001' AND m.status = 'active'
ORDER BY m.created_at DESC;

-- 3. 学生的私有学习资料 + 笔记（两张表分别归属学生子类）
SELECT 'material' AS kind, m.material_id AS id, c.name AS course, m.title
FROM student_material m
JOIN course c ON m.course_id = c.course_id
WHERE m.uploader_id = '202700130101' AND m.status = 'active'
UNION ALL
SELECT 'note' AS kind, n.note_id AS id, c.name AS course, n.title
FROM student_note n
JOIN course c ON n.course_id = c.course_id
WHERE n.student_id = '202700130101'
ORDER BY course, id;

-- ------------------------------------------------------------
-- 二、分组统计
-- ------------------------------------------------------------

-- 4. 课程选课人数与剩余名额（LEFT JOIN 保证无人的课也统计）
SELECT c.course_id, c.name, c.capacity,
       COUNT(e.enrollment_id) AS enrolled,
       c.capacity - COUNT(e.enrollment_id) AS remaining
FROM course c
LEFT JOIN enrollment e ON c.course_id = e.course_id AND e.status = 'active'
GROUP BY c.course_id, c.name, c.capacity
ORDER BY enrolled DESC;

-- 5. 每位教师的课程数与公共资料总数
SELECT a.real_name AS teacher,
       COUNT(DISTINCT c.course_id) AS courses,
       COUNT(m.material_id) AS materials
FROM account a
LEFT JOIN course c           ON c.teacher_id = a.username
LEFT JOIN teacher_material m ON m.course_id = c.course_id AND m.status = 'active'
WHERE a.role = 'teacher'
GROUP BY a.username, a.real_name;

-- 6. 教师资料类型分布
SELECT file_type, COUNT(*) AS cnt
FROM teacher_material WHERE status = 'active'
GROUP BY file_type ORDER BY cnt DESC;

-- 7. 笔记数最多的前 5 名学生（HAVING 过滤）
SELECT a.real_name, COUNT(n.note_id) AS notes
FROM student_note n JOIN account a ON n.student_id = a.username
GROUP BY a.username, a.real_name
HAVING COUNT(n.note_id) >= 1
ORDER BY notes DESC LIMIT 5;

-- 8. 每位学生的提问次数与平均引用数
SELECT a.real_name,
       COUNT(DISTINCT q.qa_id) AS asks,
       COUNT(c.chunk_id)       AS citations,
       ROUND(COUNT(c.chunk_id) / COUNT(DISTINCT q.qa_id), 2) AS avg_cite
FROM qa_log q
JOIN account a ON q.asker_id = a.username
LEFT JOIN qa_citation c ON c.qa_id = q.qa_id
GROUP BY a.username, a.real_name
ORDER BY asks DESC;

-- 8.1 学生的累计学分（直接读 student.total_credits 缓存列）
SELECT s.username, a.real_name, s.major, s.total_credits
FROM student s JOIN account a ON a.username = s.username
ORDER BY s.total_credits DESC
LIMIT 5;

-- ------------------------------------------------------------
-- 三、条件查询
-- ------------------------------------------------------------

-- 9. 课程名/教师名模糊搜索（支持 % 通配）
SELECT c.course_id, c.name, a.real_name AS teacher
FROM course c JOIN account a ON c.teacher_id = a.username
WHERE c.status = 'active'
  AND (c.name LIKE '%数据库%' OR a.real_name LIKE '%刘%');

-- 10. 某课程下按类型 + 关键字筛选教师资料
SELECT material_id, title, file_type
FROM teacher_material
WHERE course_id = 1 AND status = 'active'
  AND file_type = 'md'
  AND (title LIKE '%索引%' OR description LIKE '%索引%');

-- ------------------------------------------------------------
-- 四、事务与约束
-- ------------------------------------------------------------

-- 11. 选课事务（容量检查 + 选课写入 + 学分缓存更新，失败整体回滚）
-- 实际系统以 app.py 的 enroll 为准, 另有学生/课程行锁和学期学分上限校验。
BEGIN;
  SELECT COUNT(*) INTO @enrolled
  FROM enrollment WHERE course_id = 1 AND status = 'active';
  -- 应用中先比较 capacity, 再执行插入; 重复选课由 UNIQUE 约束兜底
  INSERT INTO enrollment (student_id, course_id) VALUES ('202700130105', 1);
  -- 学分缓存与业务写入同事务维护, 不会出现"课选上了但总学分没加"
  UPDATE student SET total_credits = total_credits + 3.5
  WHERE username = '202700130105';
COMMIT;
-- 出错时: ROLLBACK;

-- 12. 同一学生重复选课会被 UNIQUE(student_id, course_id) 拒绝
-- INSERT INTO enrollment (student_id, course_id) VALUES ('202700130101', 1);  -- 报错

-- 12.1 学号与工号跨角色不重名由 account 主键保证（无需额外触发器）
-- INSERT INTO account (username, password_hash, role, real_name)
-- VALUES ('202700130101', 'x', 'teacher', '重名测试');  -- 报错: 主键冲突

-- ------------------------------------------------------------
-- 五、数据一致性校验（可直接跑, 应返回 0 行）
-- ------------------------------------------------------------

-- 13. 已选人数超过容量的课程
SELECT c.course_id, c.name, c.capacity, COUNT(e.enrollment_id) AS enrolled
FROM course c JOIN enrollment e ON c.course_id = e.course_id AND e.status = 'active'
GROUP BY c.course_id, c.name, c.capacity
HAVING COUNT(e.enrollment_id) > c.capacity;

-- 14. 没有对应来源的孤儿向量分块
SELECT chunk_id, source_type, source_id, chunk_index
FROM doc_chunk
WHERE (source_type = 'teacher_material' AND source_id NOT IN
        (SELECT material_id FROM teacher_material WHERE status = 'active'))
   OR (source_type = 'student_material' AND source_id NOT IN
        (SELECT material_id FROM student_material WHERE status = 'active'))
   OR (source_type = 'student_note' AND source_id NOT IN (SELECT note_id FROM student_note))
   OR (source_type = 'teacher_note' AND source_id NOT IN (SELECT note_id FROM teacher_note));

-- 15. 引用了不存在资料的问答（软删除后仍被引用属正常, 这里查硬删除）
SELECT qc.qa_id, qc.source_type, qc.source_id
FROM qa_citation qc
WHERE qc.source_type = 'teacher_material'
  AND qc.source_id NOT IN (SELECT material_id FROM teacher_material);

-- 15.1 学分缓存与实际选课不一致的学生（student.total_credits 漏维护）
SELECT username, cached_total, recomputed_total
FROM v_student_credits WHERE cached_total <> recomputed_total;

-- ------------------------------------------------------------
-- 六、视图（定义见 schema.sql 第 13/14/15 节）
-- ------------------------------------------------------------

-- 16. 课程容量统计视图
SELECT * FROM v_course_stats ORDER BY remaining ASC;

-- 17. 教师资料按课程 / 类型统计视图
SELECT * FROM v_material_stats ORDER BY course_id, file_type;

-- 18. 学分缓存对账视图（cached 与 recomputed 必须一致）
SELECT * FROM v_student_credits ORDER BY username LIMIT 10;

-- ------------------------------------------------------------
-- 七、向量检索（权限过滤 + 距离排序 同一条 SQL）
--     实际向量由 pyseekdb 嵌入模型生成, 共 384 维;
--     这里用 [...] 表示占位, 执行时替换为真实向量串。
-- ------------------------------------------------------------

-- 19. 学生可见范围: 已选课程的教师公共资料 ∪ 自己上传的私有学习资料 ∪ 自己的私有笔记
SELECT source_type, source_id, chunk_index, content,
       L2_DISTANCE(embedding, '[...384 维向量...]') AS dist
FROM doc_chunk
WHERE (visibility = 'course' AND course_id IN (
          SELECT course_id FROM enrollment
          WHERE student_id = '202700130101' AND status = 'active'))
   OR (visibility = 'private' AND owner_id = '202700130101')
ORDER BY dist ASC
LIMIT 5;

-- 20. 教师可见范围: 自己所教课程的公共资料 ∪ 自己的备课笔记
SELECT source_type, source_id, chunk_index, content,
       L2_DISTANCE(embedding, '[...384 维向量...]') AS dist
FROM doc_chunk
WHERE (visibility = 'course'
       AND course_id IN (SELECT course_id FROM course WHERE teacher_id = 'T1001'))
   OR (visibility = 'private' AND owner_id = 'T1001')
ORDER BY dist ASC
LIMIT 5;

-- ------------------------------------------------------------
-- 八、混合检索与学情分析
-- ------------------------------------------------------------

-- 21. 关键词分支: 倒排表按词项取候选 chunk（权限条件同样下推）
SELECT dc.source_type, dc.source_id, dc.chunk_index, ct.term, ct.tf
FROM chunk_term ct
JOIN doc_chunk dc ON ct.chunk_id = dc.chunk_id
WHERE ct.term IN ('索引', '失效', 'b+')
  AND dc.visibility = 'course'
  AND dc.course_id IN (SELECT course_id FROM enrollment
                       WHERE student_id = '202700130101' AND status = 'active')
LIMIT 50;

-- 22. 教师课程高频问题 Top10（问题 → 引用 → 资料 → 课程 回溯）
SELECT q.question, COUNT(DISTINCT q.qa_id) AS asks
FROM qa_citation qc
JOIN qa_log q          ON q.qa_id = qc.qa_id
JOIN teacher_material m ON qc.source_type = 'teacher_material'
                       AND qc.source_id = m.material_id
JOIN course co         ON co.course_id = m.course_id
WHERE co.teacher_id = 'T1001'
GROUP BY q.question
ORDER BY asks DESC, MAX(q.qa_id) DESC
LIMIT 10;

-- 23. 零引用资料预警（从未被任何问答命中的有效资料）
SELECT m.material_id, co.name AS course, m.title
FROM teacher_material m
JOIN course co ON co.course_id = m.course_id
LEFT JOIN qa_citation qc
       ON qc.source_type = 'teacher_material' AND qc.source_id = m.material_id
WHERE co.teacher_id = 'T1001' AND m.status = 'active'
GROUP BY m.material_id, co.name, m.title
HAVING COUNT(qc.qa_id) = 0
ORDER BY m.material_id;

-- 24. 课程资料覆盖率（被引用资料数 / 有效资料数）
SELECT co.course_id, co.name,
       COUNT(DISTINCT m.material_id) AS total_materials,
       COUNT(DISTINCT CASE WHEN qc.qa_id IS NOT NULL THEN m.material_id END) AS covered
FROM course co
LEFT JOIN teacher_material m ON m.course_id = co.course_id AND m.status = 'active'
LEFT JOIN qa_citation qc     ON qc.source_type = 'teacher_material'
                            AND qc.source_id = m.material_id
WHERE co.teacher_id = 'T1001'
GROUP BY co.course_id, co.name
ORDER BY co.course_id;

-- 25. 倒排表词项文档频率（BM25 的 df 来源）
SELECT term, COUNT(*) AS df
FROM chunk_term
GROUP BY term
ORDER BY df DESC
LIMIT 10;

-- ------------------------------------------------------------
-- 九、选课履历日志（追加式审计）
-- ------------------------------------------------------------

-- 26. 某学生的完整选/退时间线（按时间倒序，含当时课程快照）
--     即使一门课选→退→重选多次，每条事件都会保留；current_status 再关联 enrollment 看当前是否在修。
SELECT l.action, l.action_at, l.course_id, l.course_name, l.credits, l.semester,
       (SELECT e.status FROM enrollment e
         WHERE e.student_id = l.student_id AND e.course_id = l.course_id) AS current_status
FROM enroll_log l
WHERE l.student_id = '202700130102'
ORDER BY l.action_at DESC, l.log_id DESC;

-- 27. 每门课被选/退的次数（教师视角，审计某门课的选课波动）
SELECT course_id, course_name,
       SUM(action = 'enroll') AS enroll_cnt,
       SUM(action = 'drop')   AS drop_cnt
FROM enroll_log
GROUP BY course_id, course_name
ORDER BY course_id;

-- ------------------------------------------------------------
-- 十、超类/子类映射的价值（同一个 account，不同子类属性）
-- ------------------------------------------------------------

-- 28. 一张表看全所有账号，再 LEFT JOIN 子类补专有属性
SELECT a.username, a.real_name, a.role,
       s.major, s.total_credits, t.title, t.department
FROM account a
LEFT JOIN student s ON s.username = a.username
LEFT JOIN teacher t ON t.username = a.username
ORDER BY a.role, a.username
LIMIT 20;

-- 29. 教师的研究生 vs 学生视角的权限口径：只有 student 子类有 total_credits
SELECT role, COUNT(*) AS accounts
FROM account GROUP BY role;
