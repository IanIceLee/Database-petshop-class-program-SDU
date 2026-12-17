"""数据库连接与事务封装。

连接路径：pylibseekdb.open(db_dir) 拉起本地实例 → 从 connection_options() 取 unix_socket
→ PyMySQL 经 unix_socket 连上，全部业务 SQL 走原生 SQL。
"""
from contextlib import contextmanager
import os
import threading

import pymysql
import pylibseekdb as seekdb

import config

_lock = threading.Lock()
_instance = None
_socket = None
_user = None


def _ensure_instance():
    """单例启动 SeekDB 嵌入式实例（线程安全）。"""
    global _instance, _socket, _user
    if _instance is not None and not _instance.closed:
        return
    with _lock:
        if _instance is not None and not _instance.closed:
            return
        os.makedirs(config.SEEKDB_DIR, exist_ok=True)
        _instance = seekdb.open(db_dir=config.SEEKDB_DIR)
        opts = _instance.connection_options()
        _socket = opts["unix_socket"]
        _user = opts["user"]


def connect(database=None, autocommit=False):
    """返回一个新的 PyMySQL 连接（每个请求/事务独立连接，保证行锁语义）。"""
    _ensure_instance()
    return pymysql.connect(
        unix_socket=_socket,
        user=_user,
        database=database or config.DATABASE,
        autocommit=autocommit,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
    )


def init_database():
    """首次运行时创建业务库（实例内默认是 test 库，业务库独立）。"""
    _ensure_instance()
    conn = pymysql.connect(unix_socket=_socket, user=_user, autocommit=True)
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS {config.DATABASE} "
                "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci"
            )
    finally:
        conn.close()


def execute(sql, params=None, fetch=False, commit=True):
    """执行单条 SQL，返回 (lastrowid / rows)。"""
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
            if fetch:
                return cur.fetchall()
            if commit:
                conn.commit()
            return cur.lastrowid
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def query(sql, params=None):
    return execute(sql, params, fetch=True, commit=False)


@contextmanager
def tx():
    """事务上下文：异常自动回滚，正常退出提交。

    用法：
        with tx() as cur:
            cur.execute(...)
            cur.execute(...)
    """
    conn = connect()
    cur = conn.cursor()
    try:
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def close_instance():
    global _instance
    if _instance is not None and not _instance.closed:
        _instance.close()
    _instance = None
