"""题目二 共享 DB 连接层 —— app.py / rag_index.py 共用同一个嵌入式实例.

SeekDB embedded 是多进程单写模型, 同一进程内只应 open 一次. 把连接抽到
这里, 让业务层和 RAG 索引层复用同一实例, 避免重复 open 冲突.
"""
import os
import sys
import signal
import atexit
import threading
from contextlib import contextmanager

import seekdb

# 数据目录放在家目录 (不要用 /tmp: 部分 WSL 环境会定期清理 /tmp, 导致数据库丢失)
DB_DIR = os.getenv(
    "SEEKDB_DB_DIR",
    os.path.expanduser("~/seekdb-labs/project2/data/seekdb_project2.db"),
)
DB_NAME = "project2"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

_lock = threading.RLock()
_inst = None


def init():
    """打开嵌入式实例 (幂等)."""
    global _inst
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
    SeekdbConnection 不是线程安全的, 所以每次调用新建, 并加进程内锁."""
    init()
    with _lock:
        c = seekdb.connect(database=DB_NAME, autocommit=True)
        try:
            yield c
        finally:
            c.close()
