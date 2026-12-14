#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""VM8 step 3: sync exported tables into MySQL air_quality_app through DataX."""
from __future__ import print_function
import subprocess, sys, os, io, json, time
from tempfile import NamedTemporaryFile
from vm_mysql import mysql, mysql_user, mysql_password

PROJECT = "/home/hadoop/air_quality_course"
EXPORT_ROOT = os.path.join(PROJECT, "export", "vm8")
TSV_ROOT = os.path.join(EXPORT_ROOT, "tsv")
JOB_ROOT = os.path.join(PROJECT, "runs", "vm8_datax")
DATAX = "/opt/module/datax/bin/datax.py"
DB = "air_quality_app"
USER = mysql_user()
JDBC = ("jdbc:mysql://127.0.0.1:3306/%s?useUnicode=true&characterEncoding=utf8"
        "&useSSL=false&rewriteBatchedStatements=true&serverTimezone=Asia/Shanghai" % DB)

_ONLY = os.environ.get("VM8_ONLY")


def sh(cmd):
    p = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out, _ = p.communicate()
    return p.returncode, out.decode("utf-8", "replace")


def mysql_count(table):
    rc, out, _ = mysql("SELECT COUNT(*) FROM %s.%s;" % (DB, table))
    out = out.strip().splitlines()
    return int(out[-1]) if rc == 0 and out and out[-1].isdigit() else -1


def strip_trailing_newline(path):
    """DataX txtfilereader emits one empty trailing record for a file ending with LF."""
    size = os.path.getsize(path)
    if size == 0:
        return False
    fh = open(path, "r+b")
    fh.seek(size - 1)
    last = fh.read(1)
    if last == b"\n":
        fh.truncate(size - 1)
        fh.close()
        return True
    fh.close()
    return False


def build_job(table, columns):
    reader_cols = [{"index": i, "type": "string"} for i in range(len(columns))]
    job = {
        "job": {
            "setting": {
                "speed": {"channel": 1},
                "errorLimit": {"record": 0, "percentage": 0.0},
            },
            "content": [{
                "reader": {
                    "name": "txtfilereader",
                    "parameter": {
                        "path": [os.path.join(TSV_ROOT, table)],
                        "encoding": "UTF-8",
                        "column": reader_cols,
                        "fieldDelimiter": "\t",
                        "nullFormat": "\\N",
                        "skipHeader": False,
                    },
                },
                "writer": {
                    "name": "mysqlwriter",
                    "parameter": {
                        "writeMode": "replace",
                        "username": USER,
                        "password": mysql_password(),
                        # backticks are required: year_month collides with the YEAR_MONTH keyword
                        "column": ["`%s`" % c for c in columns],
                        "batchSize": 1024,
                        "preSql": ["TRUNCATE TABLE %s" % table],
                        "connection": [{"jdbcUrl": JDBC, "table": [table]}],
                    },
                },
            }],
        }
    }
    return job


def main():
    if mysql_password() is None:
        raise SystemExit("Set AQ_DB_PASS in the VM environment before running this DataX job.")
    manifest = json.load(open(os.path.join(EXPORT_ROOT, "manifest.json")))
    tables = manifest["tables"]
    if _ONLY:
        keep = _ONLY.split(",")
        tables = [t for t in tables if t["table"] in keep]
    if not os.path.isdir(JOB_ROOT):
        os.makedirs(JOB_ROOT)

    report = {"datax_home": DATAX, "target_db": DB, "target_user": USER,
              "tables": [], "started_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    ok_all = True
    for t in tables:
        name = t["table"]
        cols = [c["name"] for c in t["columns"]]
        tdir = os.path.join(TSV_ROOT, name)
        # Hadoop LocalFileSystem leaves hidden .crc sidecar files; DataX would read them as data
        for fname in os.listdir(tdir):
            if fname.startswith("."):
                os.remove(os.path.join(tdir, fname))
        parts = sorted(os.listdir(tdir))
        stripped = [strip_trailing_newline(os.path.join(tdir, p)) for p in parts]
        job = build_job(name, cols)
        t0 = time.time()
        with NamedTemporaryFile(mode="w+b", prefix=name + "-", suffix=".json", dir=JOB_ROOT) as f:
            f.write(json.dumps(job, ensure_ascii=False, indent=2).encode("utf-8"))
            f.flush()
            cmd = ("source /etc/profile >/dev/null 2>&1; python %s %s --jvm='-Xms128m -Xmx384m'"
                   % (DATAX, f.name))
            rc, out = sh("bash -c \"%s\"" % cmd)
        dur = time.time() - t0
        if mysql_password():
            out = out.replace(mysql_password(), "[REDACTED]")
        elapsed_txt = out.strip().splitlines()[-6:]
        try:
            cnt = mysql_count(name)
        except Exception:
            cnt = -1
        match = (cnt == t["rows"])
        ok_all = ok_all and match and rc == 0
        report["tables"].append({
            "table": name,
            "export_rows": t["rows"],
            "mysql_rows": cnt,
            "match": bool(match),
            "datax_exit": rc,
            "seconds": round(dur, 1),
            "trailing_newline_stripped": stripped,
            "log_tail": elapsed_txt,
        })
        print("  %-30s export=%-7d mysql=%-7d %s datax_rc=%d %.1fs"
              % (name, t["rows"], cnt, "OK" if match else "MISMATCH", rc, dur))

    report["status"] = "PASS" if ok_all else "FAIL"
    report["finished_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    rp = os.path.join(EXPORT_ROOT, "load_report.json")
    f = open(rp, "wb")
    f.write(json.dumps(report, ensure_ascii=False, indent=1).encode("utf-8"))
    f.close()
    print("LOAD_STATUS=%s report=%s" % (report["status"], rp))
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
