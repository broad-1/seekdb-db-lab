-- ============================================================
-- P1 种子数据: 3 门课 / 2 教师 / 5 学生 / 选课 + 资料 + 笔记
-- 注意: teacher_id 先插入占 1,2; student 为 3,4,5,6,7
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

-- ------- 3 门课 -------
-- course_id=1 数据库原理 (teacher_id=1 刘博)
-- course_id=2 操作系统   (teacher_id=1 刘博)
-- course_id=3 计算机网络 (teacher_id=2 陈娟)
INSERT INTO course (name, teacher_id, capacity, credits, semester) VALUES
('数据库原理', 1, 30, 3.5, '2025-2026-1'),
('操作系统',   1, 25, 4.0, '2025-2026-1'),
('计算机网络', 2, 40, 3.0, '2025-2026-1');

-- ------- 选课关系 -------
-- alice(3), charlie(4), david(5), emily(6), frank(7)
-- 数据库原理(1): 3,4,5,6,7  五人
-- 操作系统(2):   3,4        两人
-- 网络(3):       3,6        两人
INSERT INTO enrollment (student_id, course_id) VALUES
(3, 1), (4, 1), (5, 1), (6, 1), (7, 1),
(3, 2), (4, 2),
(3, 3), (6, 3);

-- ------- 教学资料 (10 份) -------
INSERT INTO material (course_id, uploader_id, title, description, file_path, file_type, file_size, visibility) VALUES
-- 数据库原理 刘博(uploader_id=1)
(1, 1, '第1章-引言',        '数据库系统概述',         '/uploads/db/ch1_intro.pdf',     'pdf', 1500000, 'course'),
(1, 1, '第2章-关系模型',    '关系代数与SQL基础',      '/uploads/db/ch2_relation.pdf', 'pdf', 2100000, 'course'),
(1, 1, '第3章-索引与查询优化','索引结构与执行计划',     '/uploads/db/ch3_index.pdf',    'pdf', 1800000, 'course'),
(1, 1, '实验指导书-SQL',    'DDL和DML和多表查询实验', '/uploads/db/lab_sql.pdf',      'pdf',  900000, 'course'),
-- 操作系统 刘博
(2, 1, '第1章-概述',        '操作系统定义与发展',     '/uploads/os/ch1.pdf',          'pdf', 1200000, 'course'),
(2, 1, '第2章-进程管理',    '进程线程调度算法',       '/uploads/os/ch2.pdf',          'pdf', 2400000, 'course'),
-- 计算机网络 陈娟(uploader_id=2)
(3, 2, '第1章-概述',        'OSI与TCP/IP模型',        '/uploads/net/ch1.pdf',         'pdf', 1100000, 'course'),
(3, 2, '第4章-TCP',         'TCP可靠传输与拥塞控制',  '/uploads/net/ch4_tcp.pdf',     'pdf', 2600000, 'course'),
(3, 2, '第5章-UDP与应用层', 'DNS HTTP SMTP',          '/uploads/net/ch5_app.pdf',     'pdf', 1900000, 'course'),
(3, 2, '课程设计要求',      'Socket编程课程设计',     '/uploads/net/project.pdf',     'pdf',  800000, 'course');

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

-- ------- 验证预期 -------
-- SELECT COUNT(*) FROM user;              -- 7
-- SELECT COUNT(*) FROM course;            -- 3
-- SELECT COUNT(*) FROM enrollment;        -- 9
-- SELECT COUNT(*) FROM material;          -- 10
-- SELECT COUNT(*) FROM note;              -- 10
