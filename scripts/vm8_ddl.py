#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""VM8 step 1: build the MySQL application schema air_quality_app from Hive metastore."""
from __future__ import print_function
import sys, os, io
from vm_mysql import mysql

DB = "air_quality_app"

TABLES = [
    "ads_city_hour", "ads_city_latest", "ads_station_hour", "ads_history_23h_detail",
    "ads_aqi_sample_distribution", "ads_quality_summary",
    "dws_city_day_sample", "dws_station_day_sample", "dws_city_month_23h_sample",
    "dws_pollution_episode",
    "dim_city", "dim_station", "dim_sample_calendar", "dim_standard_period",
    "dim_source_file",
]

# table -> (kind, columns); kind: pk | uniq | idx | none
KEYS = {
    "ads_city_hour": ("pk", ["city_code", "observation_time"]),
    "ads_city_latest": ("pk", ["city_code"]),
    "ads_station_hour": ("pk", ["station_code", "observation_time"]),
    "ads_history_23h_detail": ("pk", ["city_code", "observation_time"]),
    "ads_aqi_sample_distribution": ("idx", ["statistical_scope", "city_code", "year_month"]),
    "ads_quality_summary": ("pk", ["source_table"]),
    "dws_city_day_sample": ("pk", ["city_code", "sample_period"]),
    "dws_station_day_sample": ("pk", ["station_code", "sample_period"]),
    "dws_city_month_23h_sample": ("pk", ["city_code", "sample_period", "standard_period"]),
    "dws_pollution_episode": ("idx", ["city_code", "episode_start"]),
    "dim_city": ("pk", ["city_code"]),
    "dim_station": ("pk", ["station_code"]),
    "dim_sample_calendar": ("pk", ["sample_date"]),
    "dim_standard_period": ("pk", ["standard_period"]),
    "dim_source_file": ("pk", ["source_file_id"]),
}

LONG_TEXT = set(["quality_flags"])


def mysql_out(sql):
    rc, out, _ = mysql(sql, admin=True)
    if rc:
        raise SystemExit("MySQL schema query failed; check VM credential settings.")
    return out


def hive_columns(table):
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
        if len(parts) != 2:
            continue
        rows.append((parts[0], parts[1].strip().lower()))
    return rows


def varchar_len(col):
    c = col.lower()
    if c.endswith("_url") or c.endswith("_path"):
        return 512
    if c in ("source_url", "original_project_path"):
        return 512
    if c in LONG_TEXT:
        return 255
    if "sha256" in c:
        return 80
    if c in ("source_file_id", "metadata_source_file_id", "weather_source_file_id"):
        return 64
    if c in ("city_code", "station_code"):
        return 16
    if c.endswith("_code"):
        return 24
    if "version" in c:
        return 40
    if c in ("statistical_scope", "standard_period", "sample_period"):
        return 32
    if c.endswith("_status"):
        return 48
    if c == "season":
        return 8
    if c.endswith("_name"):
        return 64
    if c == "year_month":
        return 12
    if "source_column_number" in c:
        return 16
    return 64


def mysql_type(col, typ):
    if typ.startswith("decimal"):
        return "DECIMAL(20,8)"
    if typ == "bigint":
        return "BIGINT"
    if typ == "int":
        return "INT"
    if typ == "double":
        return "DOUBLE"
    if typ == "timestamp":
        return "DATETIME"
    if typ == "date":
        return "DATE"
    if col in ("source_url", "original_project_path"):
        return "TEXT"
    if typ in ("string", "varchar", "char"):
        return "VARCHAR(%d)" % varchar_len(col)
    if typ in ("boolean", "tinyint"):
        return "TINYINT"
    raise SystemExit("unmapped type %s for %s" % (typ, col))


def build():
    lines = []
    lines.append("SET NAMES utf8mb4;")
    lines.append("CREATE DATABASE IF NOT EXISTS %s DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;" % DB)
    lines.append("USE %s;" % DB)
    meta = {}
    for t in TABLES:
        cols = hive_columns(t)
        if not cols:
            raise SystemExit("no columns for " + t)
        meta[t] = [[n, y] for n, y in cols]
        lines.append("DROP TABLE IF EXISTS %s;" % t)
        body = []
        for name, typ in cols:
            body.append("  `%s` %s" % (name, mysql_type(name, typ)))
        body.append("  `batch_id` VARCHAR(64) NOT NULL")
        body.append("  `run_id` VARCHAR(64) NOT NULL")
        kind, keycols = KEYS[t]
        if kind == "pk":
            body.append("  PRIMARY KEY (%s)" % ",".join("`%s`" % c for c in keycols))
        elif kind == "uniq":
            body.append("  UNIQUE KEY uk_%s (%s)" % (t[:20], ",".join("`%s`" % c for c in keycols)))
        elif kind == "idx":
            body.append("  KEY idx_%s (%s)" % (t[:20], ",".join("`%s`" % c for c in keycols)))
        lines.append("CREATE TABLE %s (\n%s\n) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;" % (t, ",\n".join(body)))
    return lines, meta


if __name__ == "__main__":
    ddl, meta = build()
    outdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sql")
    if not os.path.isdir(outdir):
        os.makedirs(outdir)
    path = os.path.join(outdir, "vm8_create_app.sql")
    f = io.open(path, "w", encoding="utf-8")
    f.write("\n".join(ddl) + "\n")
    f.close()
    print("DDL written: %s (%d statements incl. create db/use)" % (path, len(ddl)))
    rc, _, _ = mysql("\n".join(ddl), admin=True, batch=False)
    if rc:
        raise SystemExit("DDL execution failed")
    print("DDL_EXEC=OK")
    chk = mysql_out("SELECT table_name, table_rows FROM information_schema.tables "
                    "WHERE table_schema='%s' ORDER BY table_name;" % DB)
    print(chk)
