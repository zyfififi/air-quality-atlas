#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""VM8 step 2: export verified VM7 tables from Hive to TSV/CSV, with a machine manifest."""
from __future__ import print_function
import subprocess, sys, os, io, json, gzip, hashlib, shutil, time, glob
from vm_mysql import mysql

BATCH = "aq_core_v2_20261210_e1f0f808c0ad"
RUN = "vm7_20261210T165823Z_f59a1b"
DIM_RUN = "vm56_20261210T142046Z_2be666"
PROJECT = "/home/hadoop/air_quality_course"
EXPORT_ROOT = os.path.join(PROJECT, "export", "vm8")
TSV_ROOT = os.path.join(EXPORT_ROOT, "tsv")
CSV_ROOT = os.path.join(EXPORT_ROOT, "csv")
SQL_PATH = os.path.join(PROJECT, "sql", "vm8_export.sql")
CONF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "vm8_export_tables.json")

# table, role, scope note
TABLES = [
    ("ads_city_hour", "detail", "recent city hour, 31 cities, 2026-10-01..12-04, weather joined"),
    ("ads_station_hour", "detail", "recent station hour, 62 stations, 2026-11-03..12-04, no date crop"),
    ("ads_history_23h_detail", "detail", "history alternate-day 23h published snapshots, 2021-01-01..2026-12-03"),
    ("ads_city_latest", "summary", "latest valid published observation per city, per-city timestamps"),
    ("ads_aqi_sample_distribution", "summary", "published AQI sample interval counts with valid denominator, both scopes"),
    ("ads_quality_summary", "summary", "lightweight quality counters per source fact table"),
    ("dws_city_day_sample", "summary", "city x day observed-hour statistics, NOT official daily AQI"),
    ("dws_station_day_sample", "summary", "station x day overview supplement, not a replacement of hourly detail"),
    ("dws_city_month_23h_sample", "summary", "city x month 23h snapshot statistics, NOT daily mean / annual attainment"),
    ("dws_pollution_episode", "summary", "recent continuous AQI>100 and >200 episodes, gap breaks runs"),
    ("dim_city", "dimension", "31 selected provincial capitals with ERA5 request coordinates"),
    ("dim_station", "dimension", "62 selected fixed stations with city link and selection metrics"),
    ("dim_sample_calendar", "dimension", "planned sampling calendar for the three windows"),
    ("dim_standard_period", "dimension", "standard period boundary 2026-03-01 with GB/HJ references"),
    ("dim_source_file", "metadata", "source file registry: URL, retrieval time, original hash, retention flag"),
]

MYSQL_MAP = {
    "string": "STRING", "varchar": "STRING", "char": "STRING",
    "bigint": "LONG", "int": "LONG", "smallint": "LONG", "tinyint": "LONG",
    "double": "DOUBLE", "float": "DOUBLE", "decimal": "STRING",
    "timestamp": "DATE", "date": "DATE", "boolean": "BOOL",
}

_ONLY = os.environ.get("VM8_ONLY")
if _ONLY:
    _keep = _ONLY.split(",")
    TABLES = [x for x in TABLES if x[0] in _keep]


def sh(cmd, check=True):
    p = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = p.communicate()
    if check and p.returncode != 0:
        sys.stderr.write(out.decode("utf-8", "replace")[-3000:])
        sys.stderr.write(err.decode("utf-8", "replace")[-3000:])
        raise SystemExit("command failed: " + cmd)
    return p.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def mysql_out(sql):
    rc, out, _ = mysql(sql, admin=True)
    if rc:
        raise SystemExit("MySQL schema query failed; check VM credential settings.")
    return out


def columns(table):
    sql = ("SELECT c.COLUMN_NAME, c.TYPE_NAME FROM metastore.COLUMNS_V2 c "
           "JOIN metastore.SDS s ON c.CD_ID=s.CD_ID "
           "JOIN metastore.TBLS t ON s.SD_ID=t.SD_ID "
           "JOIN metastore.DBS d ON t.DB_ID=d.DB_ID "
           "WHERE d.NAME='air_quality_course' AND t.TBL_NAME='%s' "
           "ORDER BY c.INTEGER_IDX" % table)
    rows = []
    for line in mysql_out(sql).splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) == 2:
            rows.append((parts[0], parts[1].strip().lower()))
    return rows


def csv_escape(field):
    if field == "\\N":
        field = ""
    if ('"' in field) or ("," in field) or ("\n" in field) or ("\r" in field):
        return '"' + field.replace('"', '""') + '"'
    return field


def main():
    schema = {}
    for t, role, note in TABLES:
        cols = columns(t)
        if not cols:
            raise SystemExit("no columns: " + t)
        schema[t] = cols

    if os.path.isdir(TSV_ROOT):
        shutil.rmtree(TSV_ROOT)
    os.makedirs(TSV_ROOT)
    if not os.path.isdir(CSV_ROOT):
        os.makedirs(CSV_ROOT)

    sql = []
    sql.append("SET hive.exec.compress.output=false;")
    sql.append("SET hive.exec.dynamic.partition.mode=nonstrict;")
    for t, role, note in TABLES:
        sel = ", ".join("`%s`" % c for c, _ in schema[t]) + ", `batch_id`, `run_id`"
        trun = DIM_RUN if t.startswith("dim_") else RUN
        sql.append("INSERT OVERWRITE LOCAL DIRECTORY '%s/%s' "
                   "ROW FORMAT DELIMITED FIELDS TERMINATED BY '\\t' "
                   "SELECT %s FROM air_quality_course.%s "
                   "WHERE batch_id='%s' AND run_id='%s';"
                   % (TSV_ROOT, t, sel, t, BATCH, trun))
    f = open(SQL_PATH, "wb")
    f.write(("\n".join(sql) + "\n").encode("utf-8"))
    f.close()
    print("export SQL: %s (%d inserts)" % (SQL_PATH, len(TABLES)))

    t0 = time.time()
    hive_cmd = "bash -c 'source /etc/profile; export HADOOP_HEAPSIZE_MAX=256; hive -f " + SQL_PATH + "'"
    rc, out, err = sh(hive_cmd, check=False)
    log = open(os.path.join(EXPORT_ROOT, "hive_export.log"), "wb")
    log.write(("RC=%d\n" % rc).encode("utf-8"))
    log.write(out[-8000:].encode("utf-8", "replace"))
    log.write("\n--- STDERR ---\n".encode("utf-8"))
    log.write(err[-8000:].encode("utf-8", "replace"))
    log.close()
    if rc != 0:
        sys.stderr.write("hive export failed, see %s/hive_export.log\n" % EXPORT_ROOT)
        raise SystemExit(rc)
    print("hive export done in %.1fs" % (time.time() - t0))

    manifest = {
        "dataset_id": "air_quality_core_v2",
        "export_stage": "VM8",
        "export_batch_id": RUN,
        "source_batch_id": BATCH,
        "source_run_id": RUN,
        "source_stage": "accepted VM7 DWS/ADS on top of accepted VM56 DWD",
        "rule_version": "aq_rules_v1",
        "analysis_version": "aq_analysis_v1",
        "timezone": "Asia/Shanghai",
        "encoding": "UTF-8 without BOM",
        "csv_line_ending": "LF",
        "null_repr_csv": "empty field",
        "null_repr_tsv": "\\N",
        "units": "see column_description; co/co_24h mg/m3, other pollutants ug/m3, aqi dimensionless, temperature C, humidity %, wind m/s, wind direction degree, precipitation mm",
        "scope_policy": "recent and history are separate statistical_scope values; never UNION or sum across scopes",
        "history_scope": "alternate-day 23h published snapshots, not daily averages",
        "daily_aqi": "not computed; dws_*_day_* hold observed-hour concentration statistics only",
        "forecast": "PM2.5 forecasting cancelled by user on 2026-12-11",
        "tables": [],
    }

    total_rows = 0
    total_bytes = 0
    for t, role, note in TABLES:
        files = sorted(glob.glob(os.path.join(TSV_ROOT, t, "*")))
        if not files:
            raise SystemExit("no TSV part files for " + t)
        rows = 0
        nulls = [0] * (len(schema[t]) + 2)
        csv_path = os.path.join(CSV_ROOT, t + ".csv.gz")
        gz = gzip.open(csv_path, "wb")
        header = ",".join([c for c, _ in schema[t]] + ["batch_id", "run_id"])
        gz.write((header + "\n").encode("utf-8"))
        widths = [0] * (len(schema[t]) + 2)
        for fn in files:
            fh = io.open(fn, "rb")
            for line in fh:
                line = line.rstrip("\n").rstrip("\r")
                if not line:
                    continue
                fields = line.split("\t")
                if len(fields) != len(widths):
                    raise SystemExit("field count mismatch in %s: %d vs %d" % (fn, len(fields), len(widths)))
                rows += 1
                out_fields = []
                for i, fld in enumerate(fields):
                    if fld == "\\N":
                        nulls[i] += 1
                        out_fields.append("")
                    else:
                        if len(fld) > widths[i]:
                            widths[i] = len(fld)
                        out_fields.append(csv_escape(fld))
                gz.write(b",".join(out_fields) + b"\n")
            fh.close()
        gz.close()

        if rows == 0:
            raise SystemExit("zero rows exported for " + t)
        h = hashlib.sha256()
        with open(csv_path, "rb") as fp:
            while True:
                chunk = fp.read(1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
        size = os.path.getsize(csv_path)
        total_rows += rows
        total_bytes += size

        entry = {
            "table": t,
            "role": role,
            "scope_note": note,
            "csv_file": t + ".csv.gz",
            "csv_sha256": h.hexdigest(),
            "csv_bytes": size,
            "rows": rows,
            "source_run_id": (DIM_RUN if t.startswith("dim_") else RUN),
            "columns": [],
            "null_counts": {},
            "max_length": {},
        }
        for i, (c, typ) in enumerate(schema[t]):
            entry["columns"].append({"name": c, "hive_type": typ})
            if nulls[i]:
                entry["null_counts"][c] = nulls[i]
            if widths[i]:
                entry["max_length"][c] = widths[i]
        entry["columns"].append({"name": "batch_id", "hive_type": "string"})
        entry["columns"].append({"name": "run_id", "hive_type": "string"})
        manifest["tables"].append(entry)
        print("  %-30s rows=%-7d csv=%.3f MB" % (t, rows, size / 1048576.0))

    manifest["total_rows"] = total_rows
    manifest["total_csv_bytes"] = total_bytes
    manifest["table_count"] = len(TABLES)
    manifest["created_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    mp = os.path.join(EXPORT_ROOT, "manifest.json")
    f = open(mp, "wb")
    f.write(json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8"))
    f.close()

    sums = os.path.join(EXPORT_ROOT, "SHA256SUMS")
    f = open(sums, "wb")
    for e in manifest["tables"]:
        f.write(("%s  %s\n" % (e["csv_sha256"], e["csv_file"])).encode("utf-8"))
    f.write(("%s  manifest.json\n" % hashlib.sha256(open(mp, "rb").read()).hexdigest()).encode("utf-8"))
    f.close()
    print("MANIFEST=%s" % mp)
    print("TOTAL_ROWS=%d TOTAL_BYTES=%d" % (total_rows, total_bytes))


if __name__ == "__main__":
    main()
