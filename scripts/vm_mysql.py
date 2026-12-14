"""Local MySQL CLI helpers for the VM scripts (Python 2.7/3)."""
import os
import subprocess


def mysql_user(admin=False):
    return os.environ.get('AQ_MYSQL_ADMIN_USER' if admin else 'AQ_DB_USER',
                          'root' if admin else 'aq_sync')


def mysql_password(admin=False):
    return os.environ.get('AQ_MYSQL_ADMIN_PASS' if admin else 'AQ_DB_PASS')


def mysql(sql, admin=False, batch=True):
    """Read SQL on stdin; keep the password out of arguments and error messages."""
    cmd = ['mysql', '--user=' + mysql_user(admin), '--default-character-set=utf8mb4']
    if not admin:
        cmd.append('--host=127.0.0.1')
    if batch:
        cmd.extend(['--skip-column-names', '--batch'])
    env = os.environ.copy()
    env.pop('MYSQL_PWD', None)
    password = mysql_password(admin)
    if password is not None:
        env['MYSQL_PWD'] = password
    proc = subprocess.Popen(cmd, env=env, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = proc.communicate(sql.encode('utf-8'))
    return proc.returncode, out.decode('utf-8', 'replace'), err.decode('utf-8', 'replace')
