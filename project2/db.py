"""题目二 共享 DB 连接层 —— app.py / rag_index.py 共用同一个嵌入式实例.

SeekDB embedded 是单写者模型: 同一进程内只应 open 一次, 且不允许两个进程
同时打开同一数据目录. 把连接抽到这里, 让业务层和 RAG 索引层复用同一实例,
避免重复 open 冲突.

并发策略: 每次请求新建 connection, 不在应用层串行化; 选课/退课等写事务
由 SeekDB 的行锁 (SELECT ... FOR UPDATE) 协调, 不同学生/不同课程可以并行.
"""
import os
import sys
import signal
import atexit
import threading
from contextlib import contextmanager

try:
    import seekdb
except ImportError:
    import pyseekdb as seekdb

# 数据目录放在家目录 (不要用 /tmp: 部分 WSL 环境会定期清理 /tmp, 导致数据库丢失)
DB_DIR = os.getenv(
    "SEEKDB_DB_DIR",
    os.path.expanduser("~/seekdb-labs/project2/data/seekdb_project2.db"),
)
DB_NAME = "project2"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 显式声明 SQL-92 隔离级别, 和课件第 13 章对齐; SeekDB 默认也是 READ-COMMITTED.
# 需要对比隔离级别时可用 SEEKDB_ISOLATION 覆盖, 只接受标准四级.
ISOLATION_LEVEL = os.getenv("SEEKDB_ISOLATION", "READ COMMITTED").strip().upper()
if ISOLATION_LEVEL not in {
    "READ UNCOMMITTED",
    "READ COMMITTED",
    "REPEATABLE READ",
    "SERIALIZABLE",
}:
    ISOLATION_LEVEL = "READ COMMITTED"

_init_lock = threading.Lock()
_inst = None


def init():
    """打开嵌入式实例 (幂等, 只保护 open 本身, 不锁业务连接)."""
    global _inst
    if _inst is None:
        with _init_lock:
            if _inst is None:
                _inst = seekdb.open(db_dir=DB_DIR)
                atexit.register(close)
                # SIGTERM (kill / 容器停止) 默认不跑 atexit, 这里显式落盘后再退.
                # 否则嵌入式数据库元数据不落盘, 下次连会报 Unknown database.
                def _on_term(signum, frame):
                    close()
                    sys.exit(0)
                try:
                    signal.signal(signal.SIGTERM, _on_term)
                except (ValueError, OSError):
                    pass  # 非主线程注册会失败, 忽略
    return _inst


def close():
    """退出时正常关闭实例, 否则嵌入式数据库可能不落盘."""
    global _inst
    if _inst is not None:
        try:
            _inst.close()
        except Exception:
            pass
        _inst = None


@contextmanager
def conn():
    """每次请求新建 connection, 结束自动关闭.

    SeekdbConnection 不是线程安全的, 所以不跨线程共享; 但连接之间不再用
    进程内大锁串行化, 写事务靠数据库行锁 (SELECT ... FOR UPDATE) 保证正确性.
    """
    init()
    # 普通单条 SQL 自动提交；业务代码显式 BEGIN 后，仍由 COMMIT/ROLLBACK 结束整个事务。
    c = seekdb.connect(database=DB_NAME, autocommit=True)
    try:
        # 每条连接显式设置隔离级别, 不依赖引擎默认值.
        c.cursor().execute(
            f"SET SESSION TRANSACTION ISOLATION LEVEL {ISOLATION_LEVEL}"
        )
        yield c
    finally:
        c.close()
