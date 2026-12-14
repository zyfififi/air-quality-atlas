# -*- coding: utf-8 -*-
"""MySQL 访问层。

优先使用 PyMySQL（安装在 web/vendor 下），不可用时退化为调用本机 mysql.exe 客户端。
两种方式都返回 list[dict]，上层不需要关心实现。
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parent
VENDOR = WEB_DIR / "vendor"
if VENDOR.is_dir():
    sys.path.insert(0, str(VENDOR))

DB_CONF = {
    "host": os.environ.get("AQ_DB_HOST", "127.0.0.1"),
    "port": int(os.environ.get("AQ_DB_PORT", "3306")),
    "user": os.environ.get("AQ_DB_USER", "aq_sync"),
    "password": os.environ.get("AQ_DB_PASS", ""),
    "charset": "utf8mb4",
}

_EXE_CANDIDATES = [
    os.environ.get("AQ_MYSQL_EXE", ""),
    r"D:\ruanjian\mysql-8.0.34-winx64\bin\mysql.exe",
    r"C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe",
    r"C:\Program Files (x86)\MySQL\MySQL Server 8.0\bin\mysql.exe",
]


def find_mysql_exe():
    for p in _EXE_CANDIDATES:
        if p and Path(p).is_file():
            return p
    found = shutil.which("mysql")
    return found or None


def _load_pymysql():
    try:
        import pymysql  # noqa: F401
        return pymysql
    except Exception:
        return None


_MYSQL_EXE = find_mysql_exe()
_PYMYSQL = _load_pymysql()


def backend_name():
    if os.environ.get('AQ_OFFLINE') == '1':
        return 'offline'
    if _PYMYSQL is not None:
        return "pymysql"
    if _MYSQL_EXE:
        return "mysql-cli"
    return "none"


def _to_value(txt):
    if txt == "NULL":
        return None
    return txt


def _fetch_pymysql(sql, timeout):
    pymysql = _PYMYSQL
    conn = pymysql.connect(
        host=DB_CONF["host"], port=DB_CONF["port"], user=DB_CONF["user"],
        password=DB_CONF["password"], charset=DB_CONF["charset"],
        connect_timeout=timeout, read_timeout=timeout,
        cursorclass=pymysql.cursors.DictCursor,
    )
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def _fetch_cli(sql, timeout):
    cmd = [
        _MYSQL_EXE,
        "--host=%s" % DB_CONF["host"],
        "--port=%d" % DB_CONF["port"],
        "--user=%s" % DB_CONF["user"],
        "--default-character-set=utf8mb4",
        "--batch",
        "--raw",
        "--connect-timeout=%d" % timeout,
        "--execute=%s" % sql,
    ]
    env = os.environ.copy()
    env.pop("MYSQL_PWD", None)
    if DB_CONF["password"]:
        env["MYSQL_PWD"] = DB_CONF["password"]
    proc = subprocess.run(cmd, capture_output=True, timeout=timeout, env=env)
    out = proc.stdout.decode("utf-8", "replace")
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(err or "mysql 客户端退出码 %d" % proc.returncode)
    lines = [ln for ln in out.splitlines() if ln != ""]
    if not lines:
        return []
    header = lines[0].split("\t")
    rows = []
    for ln in lines[1:]:
        cells = ln.split("\t")
        if len(cells) != len(header):
            # 理论上不会发生；出现时按位置尽力对应
            cells = (cells + [""] * len(header))[:len(header)]
        rows.append(dict(zip(header, [_to_value(c) for c in cells])))
    return rows


def fetch(sql, timeout=15):
    """执行查询，返回 list[dict]。失败时抛异常，由上层决定是否回退。"""
    if os.environ.get('AQ_OFFLINE') == '1':
        raise RuntimeError('已启用离线快照模式')
    if _PYMYSQL is not None:
        return _fetch_pymysql(sql, timeout)
    if _MYSQL_EXE:
        return _fetch_cli(sql, timeout)
    raise RuntimeError("既没有 PyMySQL，也没有找到 mysql.exe")


def ping(timeout=5):
    try:
        fetch("SELECT 1 AS ok;", timeout=timeout)
        return True
    except Exception:
        return False


def status():
    return {
        "backend": backend_name(),
        "host": DB_CONF["host"],
        "port": DB_CONF["port"],
        "user": DB_CONF["user"],
        "alive": ping(),
    }
