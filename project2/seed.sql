-- ============================================================
-- 种子数据: 12 门课 / 6 教师 / 25 学生 / 选课 + 资料 + 笔记
-- 用户 ID: 教师 1-2 与 8-11; 学生 3-7 与 12-31
-- 课程 ID: 1-3 (基础) + 4-12 (扩展)
-- ============================================================

-- ------- 2 个教师 (user_id = 1, 2) -------
INSERT INTO user (username, password_hash, role, real_name, email) VALUES
('liubo',    'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'teacher', '刘博', 'liubo@school.edu'),
('dianachen','scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'teacher', '陈娟', 'dianachen@school.edu');

-- ------- 5 个学生 (user_id = 3, 4, 5, 6, 7) -------
INSERT INTO user (username, password_hash, role, real_name, email) VALUES
('alice',   'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '王爱丽', 'alice@school.edu'),
('charlie', 'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '张查理', 'charlie@school.edu'),
('david',   'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '李大伟', 'david@school.edu'),
('emily',   'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '赵艾米', 'emily@school.edu'),
('frank',   'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '周明翰', 'frank@school.edu');

-- ------- 20 个扩展学生 (user_id = 12 ~ 31, 显式指定防止与教师 ID 冲突) -------
INSERT INTO user (user_id, username, password_hash, role, real_name, email) VALUES
(12, 'lisiyuan',    'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '李思远', 'lisiyuan@school.edu'),
(13, 'chenxiao',    'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '陈晓',   'chenxiao@school.edu'),
(14, 'yangfan',     'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '杨帆',   'yangfan@school.edu'),
(15, 'huanglei',    'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '黄蕾',   'huanglei@school.edu'),
(16, 'wutong',      'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '吴桐',   'wutong@school.edu'),
(17, 'xujing',      'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '徐静',   'xujing@school.edu'),
(18, 'machao',      'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '马超',   'machao@school.edu'),
(19, 'zhulin',      'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '朱琳',   'zhulin@school.edu'),
(20, 'hujie',       'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '胡杰',   'hujie@school.edu'),
(21, 'guoyu',       'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '郭雨',   'guoyu@school.edu'),
(22, 'hexin',       'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '何欣',   'hexin@school.edu'),
(23, 'gaoxiang',    'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '高翔',   'gaoxiang@school.edu'),
(24, 'linke',       'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '林可',   'linke@school.edu'),
(25, 'luohao',      'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '罗浩',   'luohao@school.edu'),
(26, 'zhengshuang', 'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '郑爽',   'zhengshuang@school.edu'),
(27, 'xieting',     'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '谢婷',   'xieting@school.edu'),
(28, 'tangrui',     'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '唐睿',   'tangrui@school.edu'),
(29, 'hanxue',      'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '韩雪',   'hanxue@school.edu'),
(30, 'caoyang',     'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '曹阳',   'caoyang@school.edu'),
(31, 'dengjia',     'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'student', '邓佳',   'dengjia@school.edu');

-- ------- 4 个扩展教师 (user_id = 8 ~ 11, 显式指定) -------
INSERT INTO user (user_id, username, password_hash, role, real_name, email) VALUES
(8, 'wangfang', 'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'teacher', '王芳', 'wangfang@school.edu'),
(9, 'zhaolei',  'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'teacher', '赵磊', 'zhaolei@school.edu'),
(10, 'sunyu',   'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'teacher', '孙宇', 'sunyu@school.edu'),
(11, 'linhui',  'scrypt:32768:8:1$b3gvKZCzNR6oUawD$931aa37d8efe92c638658e87099f15e993d3f9159d497793827ad21a1e28ff0cf4eb85257558101c536ff74a1d00276807f55048aa6b7162e69c0dfbaeb57f42', 'teacher', '林慧', 'linhui@school.edu');

-- ------- 3 门课 -------
-- course_id=1 数据库原理 (teacher_id=1 刘博)
-- course_id=2 操作系统   (teacher_id=1 刘博)
-- course_id=3 计算机网络 (teacher_id=2 陈娟)
INSERT INTO course (name, teacher_id, capacity, credits, semester) VALUES
('数据库原理', 1, 30, 3.5, '2025-2026-1'),
('操作系统',   1, 25, 4.0, '2025-2026-1'),
('计算机网络', 2, 40, 3.0, '2025-2026-1');

-- ------- 9 门扩展课程 (course_id = 4 ~ 12, 显式指定) -------
INSERT INTO course (course_id, name, teacher_id, capacity, credits, semester) VALUES
(4,  '数据结构',        8, 50, 4.0, '2025-2026-1'),
(5,  '算法设计与分析',  8, 40, 3.0, '2025-2026-1'),
(6,  '计算机组成原理',  9, 45, 4.0, '2025-2026-1'),
(7,  '数字逻辑',        9, 40, 3.0, '2025-2026-2'),
(8,  '软件工程',       10, 50, 3.0, '2025-2026-1'),
(9,  'Web 应用开发',   10, 35, 3.0, '2025-2026-2'),
(10, '人工智能导论',   11, 60, 3.0, '2025-2026-1'),
(11, '机器学习基础',   11, 40, 3.5, '2025-2026-2'),
(12, '编译原理',        2, 30, 4.0, '2025-2026-2');

-- ------- 选课关系 -------
-- alice(3), charlie(4), david(5), emily(6), frank(7)
-- 数据库原理(1): 3,4,5,6,7  五人
-- 操作系统(2):   3,4        两人
-- 网络(3):       3,6        两人
INSERT INTO enrollment (student_id, course_id) VALUES
(3, 1), (4, 1), (5, 1), (6, 1), (7, 1),
(3, 2), (4, 2),
(3, 3), (6, 3);

-- ------- 扩展选课: 老生跨选新课程 + 20 名新生 -------
INSERT INTO enrollment (student_id, course_id) VALUES
-- 老生 (3-7)
(3, 4), (3, 10), (4, 6), (5, 5), (5, 8), (6, 10), (7, 4),
-- 李思远 (12)
(12, 1), (12, 4), (12, 8),
-- 陈晓 (13)
(13, 2), (13, 5), (13, 9),
-- 杨帆 (14)
(14, 3), (14, 6), (14, 10),
-- 黄蕾 (15)
(15, 4), (15, 7), (15, 11),
-- 吴桐 (16)
(16, 5), (16, 8), (16, 12),
-- 徐静 (17)
(17, 1), (17, 6), (17, 9),
-- 马超 (18)
(18, 2), (18, 7), (18, 10),
-- 朱琳 (19)
(19, 3), (19, 8), (19, 11),
-- 胡杰 (20)
(20, 4), (20, 9), (20, 12),
-- 郭雨 (21)
(21, 5), (21, 10),
-- 何欣 (22)
(22, 6), (22, 11),
-- 高翔 (23)
(23, 7), (23, 12),
-- 林可 (24)
(24, 1), (24, 8), (24, 10),
-- 罗浩 (25)
(25, 2), (25, 9), (25, 11),
-- 郑爽 (26)
(26, 3), (26, 10), (26, 12),
-- 谢婷 (27)
(27, 4), (27, 5),
-- 唐睿 (28)
(28, 6), (28, 7),
-- 韩雪 (29)
(29, 8), (29, 9),
-- 曹阳 (30)
(30, 10), (30, 11),
-- 邓佳 (31)
(31, 12), (31, 1);

-- ------- 教学资料 (10 份, 正文位于 seed_docs/, 建索引时自动抽取) -------
INSERT INTO material (course_id, uploader_id, title, description, file_path, file_type, file_size, visibility) VALUES
-- 数据库原理 刘博(uploader_id=1)
(1, 1, '第1章-引言',        '数据库系统概述',         'seed_docs/db_ch1_intro.md',    'md', 2800, 'course'),
(1, 1, '第2章-关系模型',    '关系代数与SQL基础',      'seed_docs/db_ch2_relation.md', 'md', 4200, 'course'),
(1, 1, '第3章-索引与查询优化','索引结构与执行计划',     'seed_docs/db_ch3_index.md',    'md', 4600, 'course'),
(1, 1, '实验指导书-SQL',    'DDL和DML和多表查询实验', 'seed_docs/db_lab_sql.md',      'md', 3300, 'course'),
-- 操作系统 刘博
(2, 1, '第1章-概述',        '操作系统定义与发展',     'seed_docs/os_ch1.md',          'md', 3100, 'course'),
(2, 1, '第2章-进程管理',    '进程线程调度算法',       'seed_docs/os_ch2_process.md',  'md', 4100, 'course'),
-- 计算机网络 陈娟(uploader_id=2)
(3, 2, '第1章-概述',        'OSI与TCP/IP模型',        'seed_docs/net_ch1.md',         'md', 2900, 'course'),
(3, 2, '第4章-TCP',         'TCP可靠传输与拥塞控制',  'seed_docs/net_ch4_tcp.md',     'md', 4300, 'course'),
(3, 2, '第5章-UDP与应用层', 'DNS HTTP SMTP',          'seed_docs/net_ch5_app.md',     'md', 3900, 'course'),
(3, 2, '课程设计要求',      'Socket编程课程设计',     'seed_docs/net_project.md',     'md', 3500, 'course');

-- ------- 扩展资料 (10 份, 覆盖 9 门扩展课程) -------
INSERT INTO material (course_id, uploader_id, title, description, file_path, file_type, file_size, visibility) VALUES
-- 数据结构 王芳(uploader_id=8)
(4, 8, '第1章-绪论',        '数据结构与算法复杂度',   'seed_docs/ds_ch1_intro.md',    'md', 1517, 'course'),
(4, 8, '第3章-树与二叉树',  '遍历、BST与平衡树',      'seed_docs/ds_ch3_tree.md',     'md', 1621, 'course'),
-- 算法设计与分析 王芳
(5, 8, '第2章-动态规划',    '状态设计与背包问题',     'seed_docs/algo_ch2_dp.md',     'md', 1327, 'course'),
-- 计算机组成原理 赵磊(uploader_id=9)
(6, 9, '第3章-存储层次与Cache', '映射方式与替换算法', 'seed_docs/co_ch3_cache.md',    'md', 1484, 'course'),
-- 数字逻辑 赵磊
(7, 9, '第2章-布尔代数',    '卡诺图与逻辑化简',       'seed_docs/dl_ch2_bool.md',     'md', 1305, 'course'),
-- 软件工程 孙宇(uploader_id=10)
(8, 10, '第3章-需求工程',   '需求获取与用例建模',     'seed_docs/se_ch3_requirement.md', 'md', 1467, 'course'),
-- Web 应用开发 孙宇
(9, 10, '第4章-REST接口设计', '资源、方法与状态码',   'seed_docs/web_ch4_rest.md',    'md', 1513, 'course'),
-- 人工智能导论 林慧(uploader_id=11)
(10, 11, '第1章-人工智能概述', '搜索、启发式与知识表示', 'seed_docs/ai_ch1_intro.md',  'md', 1484, 'course'),
-- 机器学习基础 林慧
(11, 11, '第2章-线性回归',  '梯度下降与正则化',       'seed_docs/ml_ch2_regression.md', 'md', 1326, 'course'),
-- 编译原理 陈娟(uploader_id=2)
(12, 2, '第2章-词法分析',   'NFA/DFA与最长匹配',      'seed_docs/comp_ch2_lexer.md',  'md', 1504, 'course');

-- ------- 学生个人笔记 (10 条) -------
INSERT INTO note (student_id, course_id, title, content) VALUES
-- alice(3)
(3, 1, '数据库-第1章笔记', '数据库与文件系统的区别: DB有独立性, 冗余控制, 并发控制. 三级模式结构: 外模式-概念模式-内模式'),
(3, 2, 'OS-进程笔记',     '进程与线程: 进程是资源分配单位, 线程是调度单位. 上下文切换开销进程远大于线程.'),
(3, 3, '网络-TCP笔记',    'TCP三次握手: SYN, SYN/ACK, ACK. 四次挥手比三次握手多一次因为FIN/ACK合并可能造成延迟.'),
-- charlie(4)
(4, 1, '关系代数笔记',    '五种基本运算: 选择sigma 投影pi 并 差 笛卡尔积. 自然连接是特殊的等值连接, 去掉重复列.'),
(4, 2, 'OS-存储笔记',     '页式存储: 逻辑地址=页号+页内偏移. TLB缓存快表, 命中时免访存.'),
-- david(5)
(5, 1, '索引笔记',        'B+树 vs B树: B+树所有数据在叶子, 范围查询顺序扫描；B树数据可能在中间节点.'),
-- emily(6)
(6, 1, 'SQL查询优化笔记', '优化器步骤: 生成逻辑计划, 规则优化, 物理计划选择. 全表扫描 vs 索引扫描由代价估计决定.'),
(6, 3, 'HTTP笔记',        'HTTP/1.1 默认长连接, Pipeline流水线；HTTP/2 多路复用 + HPACK压缩头部.'),
-- frank(7) 只选了课程1, 笔记也只落在课程1
(7, 1, '范式笔记',        'BCNF vs 3NF: BCNF要求每个决定因子都是候选键. 3NF允许主属性传递依赖.');
-- emily(6) 选了课程3, 网络相关笔记归属她
INSERT INTO note (student_id, course_id, title, content) VALUES
(6, 3, 'UDP笔记',         'UDP无连接, 不可靠, 无流控, 但延迟低开销小. 应用: DNS DHCP 流媒体.');

-- ------- 验证预期 (init_db.py 会额外插入 emily 选操作系统) -------
-- SELECT COUNT(*) FROM user;              -- 31
-- SELECT COUNT(*) FROM course;            -- 12
-- SELECT COUNT(*) FROM enrollment;        -- 67
-- SELECT COUNT(*) FROM material;          -- 20
-- SELECT COUNT(*) FROM note;              -- 10

-- ------- 问答历史 (供教师端"学情分析"演示, 不参与 RAG 检索) -------
INSERT INTO qa_log (qa_id, asker_id, question, answer, created_at) VALUES
(1,  3, 'B+树和B树的区别是什么？',           'B+树非叶子节点只存索引键, 数据全部在叶子节点, 叶子节点用链表相连, 范围查询更高效。', '2026-11-18 09:12:00'),
(2,  4, 'B+树和B树的区别是什么？',           'B树的数据可能出现在中间节点, B+树数据只在叶子节点, 因此 B+树更矮、磁盘IO更少。',       '2026-11-18 14:30:00'),
(3,  5, 'B+树和B树的区别是什么？',           '数据库索引通常采用 B+树, 因为非叶子节点能容纳更多键, 范围扫描只需遍历叶子链表。',       '2026-11-19 10:05:00'),
(4,  3, '事务的ACID特性是什么？',            '原子性、一致性、隔离性、持久性, 事务要么全部提交要么全部回滚。',                         '2026-11-19 15:20:00'),
(5,  6, 'TCP为什么需要三次握手？',           '双方都要确认收发能力和初始序号, 两次握手无法防止历史重复连接请求。',                     '2026-11-20 09:40:00'),
(6,  7, '进程和线程有什么区别？',            '进程是资源分配单位, 线程是调度单位; 线程共享进程地址空间, 切换开销更小。',               '2026-11-20 11:15:00'),
(7,  3, '哪些情况会导致索引失效？',          '索引列上用函数、隐式类型转换、前导模糊匹配、OR 条件、区分度低等。',                       '2026-11-21 10:00:00'),
(8,  6, 'HTTP/2相比HTTP/1.1有哪些改进？',    '二进制分帧、多路复用、HPACK 头部压缩、服务器推送、流优先级。',                           '2026-11-21 16:25:00'),
(9,  5, '什么是BCNF范式？',                  'BCNF 要求每个决定因子都包含候选键, 比第三范式更严格。',                                 '2026-11-22 09:30:00'),
(10, 7, 'UDP和TCP有什么区别？',              'TCP 面向连接、可靠、字节流; UDP 无连接、不可靠、面向报文、开销小延迟低。',               '2026-11-22 14:10:00'),
(11, 3, '数据库系统相比文件系统有哪些优点？', '数据结构化、共享性高冗余低、数据独立性高、由 DBMS 统一管理和控制。',                     '2026-11-23 09:20:00'),
(12, 6, 'OSI七层模型和TCP/IP四层模型如何对应？', '网络接口层对应物理层和数据链路层, 网际层对应网络层, 传输层对应传输层, 应用层对应会话/表示/应用层。', '2026-11-23 15:00:00');

INSERT INTO qa_citation (qa_id, source_type, source_id, chunk_index, chunk_id, content_snippet) VALUES
(1,  'material', 3, 0, NULL, 'B+ 树的非叶子节点只保存索引键, 所有数据记录都保存在叶子节点'),
(2,  'material', 3, 0, NULL, 'B 树的数据可能出现在中间节点, B+ 树数据只在叶子节点'),
(3,  'material', 3, 0, NULL, 'B+ 树的范围查询更高效, 叶子节点之间用指针连成有序链表'),
(4,  'material', 2, 0, NULL, '事务具有 ACID 四个特性: 原子性、一致性、隔离性和持久性'),
(5,  'material', 8, 0, NULL, '需要三次握手的原因是双方都要确认收发能力并同步初始序号'),
(6,  'material', 6, 0, NULL, '进程是资源分配单位, 线程是 CPU 调度的基本单位'),
(7,  'material', 3, 0, NULL, '在索引列上使用函数、隐式类型转换、前导模糊匹配都会导致索引失效'),
(8,  'material', 9, 0, NULL, 'HTTP/2 使用二进制分帧和多路复用, 解决 HTTP/1.1 的队头阻塞'),
(9,  'material', 2, 0, NULL, 'BCNF 要求每个决定因子都包含候选键, 比第三范式更严格'),
(10, 'material', 9, 0, NULL, 'UDP 无连接、不可靠、面向报文; TCP 面向连接、可靠、面向字节流'),
(11, 'material', 1, 0, NULL, '数据库系统具有数据结构化、共享性高冗余度低、数据独立性高、由 DBMS 统一管理等特点'),
(12, 'material', 7, 0, NULL, '网络接口层对应物理层和数据链路层, 网际层对应网络层, 应用层对应会话、表示和应用层');
