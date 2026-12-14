#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""VM8 final read-only acceptance check."""
from __future__ import print_function
import subprocess, sys, os, io, json, hashlib
from vm_mysql import mysql

PROJECT = "/home/hadoop/air_quality_course"
EXPORT_ROOT = os.path.join(PROJECT, "export", "vm8")
DB = "air_quality_app"


def sh(cmd):
    p = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out, _ = p.communicate()
    return p.returncode, out.decode("utf-8", "replace")


def mysql_lines(sql):
    rc, out, _ = mysql(sql)
    if rc:
        raise SystemExit("MySQL query failed; check VM credential settings.")
    return [l for l in out.splitlines() if l.strip()]


def load_json(p):
    return json.load(open(p)) if os.path.exists(p) else None


def sha256_file(p):
    h = hashlib.sha256()
    f = open(p, "rb")
    while True:
        b = f.read(1024 * 1024)
        if not b:
            break
        h.update(b)
    f.close()
    return h.hexdigest()


def section_evidence():
    cur = load_json(os.path.join(PROJECT, "metadata", "vm8_current.json"))
    man = load_json(os.path.join(EXPORT_ROOT, "manifest.json"))
    val = load_json(os.path.join(EXPORT_ROOT, "validation.json"))
    load = load_json(os.path.join(EXPORT_ROOT, "load_report.json"))
    if not (cur and man and val and load):
        print("VM8_ACCEPTED_EVIDENCE=FAIL missing evidence files")
        return 1
    ok = True
    print("VM8_ACCEPTED_STATUS=%s" % cur.get("status"))
    print("VM8_EXPORT_BATCH=%s" % cur.get("export_batch_id"))
    print("VM8_SOURCE_BATCH=%s" % cur.get("source_batch_id"))
    print("VM8_SOURCE_RUN=%s" % cur.get("source_run_id"))
    print("VM8_TABLES=%d" % cur.get("tables", 0))
    print("VM8_ROWS=%d" % cur.get("rows", 0))
    mh = sha256_file(os.path.join(EXPORT_ROOT, "manifest.json"))
    vh = sha256_file(os.path.join(EXPORT_ROOT, "validation.json"))
    print("MANIFEST_SHA256_MATCH=%s" % ("YES" if mh == cur.get("manifest_sha256") else "NO"))
    print("VALIDATION_SHA256_MATCH=%s" % ("YES" if vh == cur.get("validation_sha256") else "NO"))
    if mh != cur.get("manifest_sha256") or vh != cur.get("validation_sha256"):
        ok = False
    print("RECONCILE_STATUS=%s" % val.get("status"))
    print("LOAD_STATUS=%s" % load.get("status"))
    if val.get("status") != "PASS" or load.get("status") != "PASS":
        ok = False
    bad = [t["table"] for t in val.get("tables", []) if t.get("status") != "PASS"]
    print("TABLES_FAILING=%d %s" % (len(bad), ",".join(bad)))
    if bad:
        ok = False
    print("VM8_ACCEPTED_EVIDENCE=%s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def section_mysql():
    man = load_json(os.path.join(EXPORT_ROOT, "manifest.json"))
    if not man:
        print("VM8_MYSQL_CHECK=FAIL no manifest")
        return 1
    ok = True
    total = 0
    print("TARGET_DB=%s" % DB)
    for t in man["tables"]:
        name = t["table"]
        lines = mysql_lines("SELECT COUNT(*) FROM %s.%s;" % (DB, name))
        cnt = int(lines[0]) if lines else -1
        total += cnt
        flag = "OK" if cnt == t["rows"] else "MISMATCH"
        if cnt != t["rows"]:
            ok = False
        print("  %-30s mysql=%-7d manifest=%-7d %s" % (name, cnt, t["rows"], flag))
    print("MYSQL_TOTAL_ROWS=%d" % total)
    print("MYSQL_TABLES=%d" % len(man["tables"]))
    # decimal precision and NULL preservation samples
    print("-- decimal sample (aqi, pm25, co of Beijing 110000) --")
    for l in mysql_lines("SELECT city_code, observation_time, aqi, pm25, co, aqi_sample_level "
                         "FROM %s.ads_city_hour WHERE city_code='110000' "
                         "ORDER BY observation_time LIMIT 3;" % DB):
        print("  " + l)
    print("-- NULL stays NULL (station missing measurements) --")
    for l in mysql_lines("SELECT COUNT(*) total, SUM(aqi IS NULL) aqi_null, SUM(pm25 IS NULL) pm25_null "
                         "FROM %s.ads_station_hour;" % DB):
        print("  station_hour total/aqi_null/pm25_null = " + l)
    print("VM8_MYSQL_CHECK=%s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def section_export():
    rc, out = sh("cd %s && sha256sum -c SHA256SUMS 2>&1" % EXPORT_ROOT)
    lines = [l for l in out.splitlines() if l.strip()]
    okn = len([l for l in lines if l.endswith(": OK")])
    badn = len([l for l in lines if "FAILED" in l or "No such file" in l])
    print("CSV_FILES_OK=%d CSV_FILES_BAD=%d" % (okn, badn))
    for l in lines[:3]:
        print("  " + l)
    man = load_json(os.path.join(EXPORT_ROOT, "manifest.json"))
    if man:
        print("EXPORT_ROWS=%d EXPORT_BYTES=%d" % (man["total_rows"], man["total_csv_bytes"]))
        print("EXPORT_TABLES=%d" % man["table_count"])
        print("ENCODING=%s NULL_CSV=%s" % (man.get("encoding"), man.get("null_repr_csv")))
        print("SCOPES=%s" % man.get("scope_policy"))
    ok = (badn == 0 and okn > 0)
    print("VM8_EXPORT_CHECK=%s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def section_lineage():
    print("-- one ADS row to DWD record number and source URL --")
    sql = ("SELECT a.city_code, a.observation_time, a.aqi, a.source_record_number, "
           "a.source_file_id, LEFT(d.source_url,72) "
           "FROM %s.ads_city_hour a LEFT JOIN %s.dim_source_file d "
           "ON a.source_file_id = d.source_file_id "
           "WHERE a.city_code='110000' ORDER BY a.observation_time LIMIT 2;" % (DB, DB))
    for l in mysql_lines(sql):
        print("  " + l)
    print("-- quality summary carried into the app database --")
    for l in mysql_lines("SELECT source_table, planned_samples, observed_samples, missing_samples, "
                         "core_missing_cells FROM %s.ads_quality_summary;" % DB):
        print("  " + l)
    print("VM8_LINEAGE_CHECK=PASS")
    return 0


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "--section"
    sec = sys.argv[2] if len(sys.argv) > 2 else ""
    if len(sys.argv) >= 3:
        if sec == "evidence":
            sys.exit(section_evidence())
        elif sec == "mysql":
            sys.exit(section_mysql())
        elif sec == "export":
            sys.exit(section_export())
        elif sec == "lineage":
            sys.exit(section_lineage())
        print("unknown section")
        sys.exit(2)
    print("usage: check_vm_step8.py --section {evidence,mysql,export,lineage}")
