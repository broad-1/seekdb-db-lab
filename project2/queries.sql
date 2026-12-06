-- ============================================================
-- 题目二 · 关键业务 SQL 与统计查询（演示/答辩用）
-- 说明: 本项目运行时不依赖本文件, 业务 SQL 内嵌在 app.py 中;
--       本文件用于集中展示建表之外的查询能力: 多表关联、分组统计、
--       条件查询、事务、约束校验与向量检索。
-- 数据库: project2 (SeekDB, MySQL 兼容语法)
-- ============================================================

-- ------------------------------------------------------------
-- 一、多表关联查询
-- ------------------------------------------------------------

-- 1. 某学生已选课程及授课教师
SELECT c.course_id, c.name, c.credits, u.real_name AS teacher, e.enrolled_at
FROM enrollment e
JOIN course c ON e.course_id = c.course_id
JOIN user u   ON c.teacher_id = u.user_id
WHERE e.student_id = 3 AND e.status = 'active'
ORDER BY c.course_id;

-- 2. 某教师所授课程的教学资料（含上传者、大小）
SELECT m.material_id, c.name AS course, m.title, m.file_type,
       ROUND(m.file_size / 1024, 1) AS size_kb, m.created_at
FROM material m
JOIN course c ON m.course_id = c.course_id
WHERE c.teacher_id = 1 AND m.status = 'active'
ORDER BY m.created_at DESC;

-- 3. 学生的笔记 + 对应课程 + 教师
SELECT n.note_id, c.name AS course, n.title, n.updated_at
FROM note n
JOIN course c ON n.course_id = c.course_id
WHERE n.student_id = 3
ORDER BY n.updated_at DESC;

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

-- 5. 每位教师的课程数与资料总数
SELECT u.real_name AS teacher,
       COUNT(DISTINCT c.course_id) AS courses,
       COUNT(m.material_id) AS materials
FROM user u
LEFT JOIN course c   ON c.teacher_id = u.user_id
LEFT JOIN material m ON m.course_id = c.course_id AND m.status = 'active'
WHERE u.role = 'teacher'
GROUP BY u.user_id, u.real_name;

-- 6. 资料类型分布
SELECT file_type, COUNT(*) AS cnt
FROM material WHERE status = 'active'
GROUP BY file_type ORDER BY cnt DESC;

-- 7. 笔记数最多的前 5 名学生（HAVING 过滤）
SELECT u.real_name, COUNT(n.note_id) AS notes
FROM note n JOIN user u ON n.student_id = u.user_id
GROUP BY u.user_id, u.real_name
HAVING COUNT(n.note_id) >= 1
ORDER BY notes DESC LIMIT 5;

-- 8. 每位学生的提问次数与平均引用数
SELECT u.real_name,
       COUNT(DISTINCT q.qa_id) AS asks,
       COUNT(c.chunk_id)       AS citations,
       ROUND(COUNT(c.chunk_id) / COUNT(DISTINCT q.qa_id), 2) AS avg_cite
FROM qa_log q
JOIN user u ON q.asker_id = u.user_id
LEFT JOIN qa_citation c ON c.qa_id = q.qa_id
GROUP BY u.user_id, u.real_name
ORDER BY asks DESC;

-- ------------------------------------------------------------
-- 三、条件查询
-- ------------------------------------------------------------

-- 9. 课程名/教师名模糊搜索（支持 % 通配）
SELECT c.course_id, c.name, u.real_name AS teacher
FROM course c JOIN user u ON c.teacher_id = u.user_id
WHERE c.status = 'active'
  AND (c.name LIKE '%数据库%' OR u.real_name LIKE '%刘%');

-- 10. 某课程下按类型 + 关键字筛选资料
SELECT material_id, title, file_type
FROM material
WHERE course_id = 1 AND status = 'active' AND visibility = 'course'
  AND file_type = 'pdf'
  AND (title LIKE '%事务%' OR description LIKE '%事务%');

-- ------------------------------------------------------------
-- 四、事务与约束
-- ------------------------------------------------------------

-- 11. 选课事务（容量检查 + 插入，失败回滚）
BEGIN;
  SELECT COUNT(*) INTO @enrolled
  FROM enrollment WHERE course_id = 1 AND status = 'active';
  -- 应用中先比较 capacity, 再执行插入; 重复选课由 UNIQUE 约束兜底
  INSERT INTO enrollment (student_id, course_id) VALUES (5, 1);
COMMIT;
-- 出错时: ROLLBACK;

-- 12. 同名学生重复选课会被 UNIQUE(student_id, course_id) 拒绝
-- INSERT INTO enrollment (student_id, course_id) VALUES (3, 1);  -- 报错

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
WHERE (source_type = 'material' AND source_id NOT IN
        (SELECT material_id FROM material WHERE status = 'active'))
   OR (source_type = 'note' AND source_id NOT IN (SELECT note_id FROM note));

-- 15. 引用了不存在资料的问答（软删除后仍被引用属正常, 这里查硬删除）
SELECT qc.qa_id, qc.source_type, qc.source_id
FROM qa_citation qc
WHERE qc.source_type = 'material'
  AND qc.source_id NOT IN (SELECT material_id FROM material);

-- ------------------------------------------------------------
-- 六、视图（定义见 schema.sql 第 9/10 节）
-- ------------------------------------------------------------

-- 16. 课程容量统计视图
SELECT * FROM v_course_stats ORDER BY remaining ASC;

-- 17. 资料按课程 / 类型统计视图
SELECT * FROM v_material_stats ORDER BY course_id, file_type;

-- ------------------------------------------------------------
-- 七、向量检索（权限过滤 + 距离排序 同一条 SQL）
--     实际向量由 pyseekdb 嵌入模型生成, 共 384 维;
--     这里用 [0.01, 0.02, ...] 表示占位, 执行时替换为真实向量串。
-- ------------------------------------------------------------

-- 18. 学生可见范围: 已选课程的公开资料 ∪ 自己的私有笔记
SELECT source_type, source_id, chunk_index, content,
       L2_DISTANCE(embedding, '[...384 维向量...]') AS dist
FROM doc_chunk
WHERE (visibility = 'course' AND course_id IN (
          SELECT course_id FROM enrollment
          WHERE student_id = 3 AND status = 'active'))
   OR (visibility = 'private' AND owner_id = 3)
ORDER BY dist ASC
LIMIT 5;

-- 19. 教师可见范围: 自己所教课程的公开资料
SELECT source_type, source_id, chunk_index, content,
       L2_DISTANCE(embedding, '[...384 维向量...]') AS dist
FROM doc_chunk
WHERE visibility = 'course'
  AND course_id IN (SELECT course_id FROM course WHERE teacher_id = 1)
ORDER BY dist ASC
LIMIT 5;

-- ------------------------------------------------------------
-- 八、混合检索与学情分析
-- ------------------------------------------------------------

-- 20. 关键词分支: 倒排表按词项取候选 chunk（权限条件同样下推）
SELECT dc.source_type, dc.source_id, dc.chunk_index, ct.term, ct.tf
FROM chunk_term ct
JOIN doc_chunk dc ON ct.chunk_id = dc.chunk_id
WHERE ct.term IN ('索引', '失效', 'b+')
  AND dc.visibility = 'course'
  AND dc.course_id IN (SELECT course_id FROM enrollment
                       WHERE student_id = 3 AND status = 'active')
LIMIT 50;

-- 21. 教师课程高频问题 Top10（问题 → 引用 → 资料 → 课程 回溯）
SELECT q.question, COUNT(DISTINCT q.qa_id) AS asks
FROM qa_citation qc
JOIN qa_log q     ON q.qa_id = qc.qa_id
JOIN material m   ON qc.source_type = 'material' AND qc.source_id = m.material_id
JOIN course co    ON co.course_id = m.course_id
WHERE co.teacher_id = 1
GROUP BY q.question
ORDER BY asks DESC, MAX(q.qa_id) DESC
LIMIT 10;

-- 22. 零引用资料预警（从未被任何问答命中的有效资料）
SELECT m.material_id, co.name AS course, m.title
FROM material m
JOIN course co ON co.course_id = m.course_id
LEFT JOIN qa_citation qc
       ON qc.source_type = 'material' AND qc.source_id = m.material_id
WHERE co.teacher_id = 1 AND m.status = 'active'
GROUP BY m.material_id, co.name, m.title
HAVING COUNT(qc.qa_id) = 0
ORDER BY m.material_id;

-- 23. 课程资料覆盖率（被引用资料数 / 有效资料数）
SELECT co.course_id, co.name,
       COUNT(DISTINCT m.material_id) AS total_materials,
       COUNT(DISTINCT CASE WHEN qc.qa_id IS NOT NULL THEN m.material_id END) AS covered
FROM course co
LEFT JOIN material m   ON m.course_id = co.course_id AND m.status = 'active'
LEFT JOIN qa_citation qc ON qc.source_type = 'material' AND qc.source_id = m.material_id
WHERE co.teacher_id = 1
GROUP BY co.course_id, co.name
ORDER BY co.course_id;

-- 24. 倒排表词项文档频率（BM25 的 df 来源）
SELECT term, COUNT(*) AS df
FROM chunk_term
GROUP BY term
ORDER BY df DESC
LIMIT 10;
