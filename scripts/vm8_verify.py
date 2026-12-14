#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""VM8 step 4: whole-table reconciliation (TSV ground truth -> CSV export -> MySQL app DB)."""
from __future__ import print_function
import sys, os, io, json, gzip, hashlib, time, glob
from decimal import Decimal
from vm_mysql import mysql

PROJECT = "/home/hadoop/air_quality_course"
EXPORT_ROOT = os.path.join(PROJECT, "export", "vm8")
TSV_ROOT = os.path.join(EXPORT_ROOT, "tsv")
CSV_ROOT = os.path.join(EXPORT_ROOT, "csv")
DB = "air_quality_app"
VM7_VALIDATION = os.path.join(PROJECT, "runs", "vm7_20261210T165823Z_f59a1b", "validation.json")
DIM_EXPECTED = {"dim_city": 31, "dim_station": 62, "dim_sample_calendar": 1115,
                "dim_standard_period": 2, "dim_source_file": 1334}
NUMERIC_HIVE = ("decimal", "int", "bigint", "double", "float", "smallint", "tinyint")


def mysql_lines(sql):
    rc, out, _ = mysql(sql)
    if rc != 0:
        raise SystemExit("mysql failed: " + sql[:160])
    return [l for l in out.splitlines() if l.strip()]


def sha256_file(p):
    h = hashlib.sha256()
    fh = open(p, "rb")
    while True:
        b = fh.read(1024 * 1024)
        if not b:
            break
        h.update(b)
    fh.close()
    return h.hexdigest()


def is_numeric(hive_type):
    base = hive_type.split("(")[0]
    return base in NUMERIC_HIVE


def is_string(hive_type):
    return hive_type.split("(")[0] in ("string", "varchar", "char")


def tsv_stats(table, ncols):
    rows = 0
    nulls = [0] * ncols
    empties = [0] * ncols
    num_sum = [Decimal(0)] * ncols
    len_sum = [0] * ncols
    for fn in sorted(glob.glob(os.path.join(TSV_ROOT, table, "*"))):
        if os.path.basename(fn).startswith("."):
            continue
        fh = io.open(fn, "rb")
        for line in fh:
            line = line.rstrip("\n")
            if not line:
                continue
            f = line.split("\t")
            if len(f) != ncols:
                raise SystemExit("field count %d != %d in %s" % (len(f), ncols, fn))
            rows += 1
            for i, v in enumerate(f):
                if v == "\\N":
                    nulls[i] += 1
                elif v == "":
                    empties[i] += 1
                else:
                    len_sum[i] += len(v)
                    try:
                        num_sum[i] += Decimal(v)
                    except Exception:
                        pass
        fh.close()
    return rows, nulls, empties, num_sum, len_sum


def main():
    manifest = json.load(open(os.path.join(EXPORT_ROOT, "manifest.json")))
    vm7 = json.load(open(VM7_VALIDATION))
    vm7_rows = dict((t["table"], t["rows"]) for t in vm7["tables"])

    report = {"status": "PASS", "tables": [],
              "null_semantics": "NULL is \\N in TSV and NULL in MySQL; empty string stays empty string in both; CSV shows both as an empty field",
              "checked_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    for t in manifest["tables"]:
        name = t["table"]
        cols = [c["name"] for c in t["columns"]]
        types = dict((c["name"], c["hive_type"]) for c in t["columns"])
        entry = {"table": name, "export_rows": t["rows"], "checks": {}, "problems": []}

        expected = vm7_rows.get(name) or DIM_EXPECTED.get(name)
        entry["upstream_rows"] = expected
        if expected is not None and expected != t["rows"]:
            entry["problems"].append("upstream_rows %s != export_rows %s" % (expected, t["rows"]))

        rows, nulls, empties, num_sum, len_sum = tsv_stats(name, len(cols))
        if rows != t["rows"]:
            entry["problems"].append("tsv_rows %s != manifest %s" % (rows, t["rows"]))

        # MySQL side: one query for counts, nulls and empty strings
        exprs = []
        for i, c in enumerate(cols):
            exprs.append("SUM(`%s` IS NULL)" % c)
            if is_string(types[c]):
                exprs.append("SUM(`%s` = '')" % c)
        line = mysql_lines("SELECT COUNT(*), %s FROM %s.%s;" % (", ".join(exprs), DB, name))[0]
        parts = line.split("\t")
        mysql_rows = int(parts[0])
        entry["mysql_rows"] = mysql_rows
        if mysql_rows != t["rows"]:
            entry["problems"].append("mysql_rows %s != export_rows %s" % (mysql_rows, t["rows"]))
        p = 1
        null_bad, empty_bad = {}, {}
        for i, c in enumerate(cols):
            mv = int(parts[p]); p += 1
            if mv != nulls[i]:
                null_bad[c] = [nulls[i], mv]
            if is_string(types[c]):
                ev = int(parts[p]); p += 1
                if ev != empties[i]:
                    empty_bad[c] = [empties[i], ev]
        entry["checks"]["row_counts_equal"] = (mysql_rows == t["rows"] == rows)
        entry["checks"]["null_counts_equal"] = not null_bad
        entry["checks"]["empty_string_counts_equal"] = not empty_bad
        if null_bad:
            entry["problems"].append("NULL mismatch: " + json.dumps(null_bad))
        if empty_bad:
            entry["problems"].append("empty-string mismatch: " + json.dumps(empty_bad))

        # value checks: numeric SUM and string byte length
        bad = {}
        for i, c in enumerate(cols):
            if is_numeric(types[c]):
                mv_line = mysql_lines("SELECT SUM(`%s`) FROM %s.%s;" % (c, DB, name))[0]
                mv = Decimal(mv_line) if mv_line not in ("NULL", "") else Decimal(0)
                if abs(mv - num_sum[i]) > Decimal("0.000001"):
                    bad[c] = [str(num_sum[i]), str(mv)]
            else:
                mv_line = mysql_lines("SELECT SUM(LENGTH(`%s`)) FROM %s.%s;" % (c, DB, name))[0]
                mv = int(mv_line) if mv_line not in ("NULL", "") else 0
                if mv != len_sum[i]:
                    bad[c] = [len_sum[i], mv]
        entry["checks"]["value_totals_equal"] = not bad
        if bad:
            entry["problems"].append("value total mismatch: " + json.dumps(bad))

        # refresh manifest statistics so J0 sees NULL and empty string separately
        t["null_counts"] = dict((cols[i], nulls[i]) for i in range(len(cols)) if nulls[i])
        t["empty_string_counts"] = dict((cols[i], empties[i]) for i in range(len(cols)) if empties[i])
        t["csv_sha256"] = sha256_file(os.path.join(CSV_ROOT, name + ".csv.gz"))

        entry["status"] = "PASS" if not entry["problems"] else "FAIL"
        if entry["status"] != "PASS":
            report["status"] = "FAIL"
        report["tables"].append(entry)
        print("  %-30s rows csv=%-7d mysql=%-7d upstream=%-6s %s"
              % (name, t["rows"], mysql_rows, entry["upstream_rows"], entry["status"]))
        for pr in entry["problems"]:
            print("      ! " + pr[:260])

    manifest["null_representation"] = "CSV empty field = NULL or empty string; use null_counts vs empty_string_counts"
    manifest["verified_at_utc"] = report["checked_at_utc"]
    manifest["total_rows"] = sum(t["rows"] for t in manifest["tables"])
    mp = os.path.join(EXPORT_ROOT, "manifest.json")
    f = open(mp, "wb")
    f.write(json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8"))
    f.close()

    sums = os.path.join(EXPORT_ROOT, "SHA256SUMS")
    f = open(sums, "wb")
    for e in manifest["tables"]:
        f.write(("%s  csv/%s\n" % (e["csv_sha256"], e["csv_file"])).encode("utf-8"))
    f.write(("%s  manifest.json\n" % sha256_file(mp)).encode("utf-8"))
    f.close()

    report["total_rows"] = manifest["total_rows"]
    rp = os.path.join(EXPORT_ROOT, "validation.json")
    f = open(rp, "wb")
    f.write(json.dumps(report, ensure_ascii=False, indent=1).encode("utf-8"))
    f.close()

    cur = {
        "status": "ACCEPTED_VM8" if report["status"] == "PASS" else "REJECTED_VM8",
        "export_batch_id": manifest["export_batch_id"],
        "source_batch_id": manifest["source_batch_id"],
        "source_run_id": manifest["source_run_id"],
        "target_database": DB,
        "tables": len(manifest["tables"]),
        "rows": report["total_rows"],
        "manifest_sha256": sha256_file(mp),
        "validation_sha256": sha256_file(rp),
        "verified_at_utc": report["checked_at_utc"],
    }
    cp = os.path.join(PROJECT, "metadata", "vm8_current.json")
    f = open(cp, "wb")
    f.write(json.dumps(cur, ensure_ascii=False, indent=1).encode("utf-8"))
    f.close()
    print("VM8_RECONCILE=%s tables=%d rows=%d" % (report["status"], len(manifest["tables"]), report["total_rows"]))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
